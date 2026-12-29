"""Measures step by step. Runs in the study worker, which has the key for Gemini.

The rules are those of study_work.py: claim the run, work without a database connection, save
every step on its own, and only if this attempt is still the current one. Free limits often end
in the middle, so a run that failed can continue later, and nothing is paid twice.
"""

import time
import traceback
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from pydantic import TypeAdapter
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_engine
from app.evaluation.dataset import Question
from app.evaluation.library import Method, get_library
from app.evaluation.measures import (
    AnswerScore,
    SearchScores,
    Summary,
    summarize_answers,
    summarize_search,
)
from app.evaluation.runner import (
    PacedModel,
    describe_settings,
    judge_answer,
    measure_answer,
    measure_search,
    warm_up,
)
from app.models import EvaluationRun
from app.providers.llm import LlmUnavailable, get_judge_llm, get_study_llm
from app.repositories import evaluation
from app.services.evaluation import QUEUE_PATIENCE, Kind, questions_for
from app.worker import queue

logger = structlog.get_logger()

# Waiting time after failures in a row, as for study material.
RETRY_DELAYS = (timedelta(minutes=1), timedelta(minutes=2), timedelta(minutes=5))
MAX_FAILURES = len(RETRY_DELAYS) + 1
# A worker that did not report for this long is dead. Longer than the slowest step: the judge
# needs about 14 calls, and with a minute for each it would still finish.
WORK_PATIENCE = timedelta(minutes=25)
# After this time, the run goes back to the end of the queue. So summaries of students never
# wait for hours, and no task comes near the time limit of Celery.
SLICE_SECONDS = 3 * 60

read_search_scores: TypeAdapter[SearchScores] = TypeAdapter(SearchScores)


@dataclass(frozen=True)
class Claim:
    run_id: uuid.UUID
    attempt: int
    kind: Kind
    method: Method | None
    with_judge: bool


def work(run_id: uuid.UUID) -> None:
    claim = _claim(run_id)
    if claim is None:
        return
    try:
        measure = _measure_search if claim.kind == "search" else _measure_answers
        if measure(claim):
            _finish_run(claim)
    except LlmUnavailable:
        _wait_or_give_up(claim, "MODEL_UNAVAILABLE")
    except Exception as exc:
        logger.error(
            "evaluation_error",
            attempt=claim.attempt,
            error_type=type(exc).__name__,
            stack="".join(traceback.format_tb(exc.__traceback__)),
        )
        _wait_or_give_up(claim, "EVALUATION_FAILED")


def _measure_search(claim: Claim) -> bool:
    """All questions at once: it takes about a minute."""
    warm_up()
    library = get_library()
    rows = [(q, measure_search(library, q)) for q in questions_for("search")]
    with Session(get_engine()) as session:
        run = _get_current(session, claim)
        if run is None:
            return False
        for question, scores in rows:
            evaluation.save_scores(
                session,
                run.id,
                question.id,
                read_search_scores.dump_python(scores, mode="json"),
            )
        _step_done(run, 1, summarize_search(rows))
        session.commit()
    return True


def _measure_answers(claim: Claim) -> bool:
    """False if there is more to do, or if the result is no longer wanted."""
    pause = get_settings().evaluation_seconds_between_calls
    llm = PacedModel(get_study_llm(), pause)
    judge_llm = PacedModel(get_judge_llm(), pause)
    warm_up()
    library = get_library()
    method: Method = claim.method or "hybrid+"
    with Session(get_engine()) as session:
        saved = evaluation.load_scores(session, claim.run_id)
    scores = {id_: AnswerScore.model_validate(score) for id_, score in saved.items()}

    started = time.monotonic()
    for question in questions_for("answers"):
        score = scores.get(question.id)
        if score and (score.judge or not claim.with_judge):
            continue  # Finished earlier. So every slice measures at least one more.
        if score is None:
            score = scores[question.id] = measure_answer(llm, library, question, method)
            if not _save_answer(claim, question, scores):
                return False
        if claim.with_judge:
            score.judge = judge_answer(judge_llm, library, question, score, method)
            if not _save_answer(claim, question, scores):
                return False
        if time.monotonic() - started > SLICE_SECONDS:
            _hand_back(claim)
            return False
    return True


def _save_answer(claim: Claim, question: Question, scores: dict[str, AnswerScore]) -> bool:
    questions = [q for q in questions_for("answers") if q.id in scores]
    steps = len(scores) + sum(score.judge is not None for score in scores.values())
    with Session(get_engine()) as session:
        run = _get_current(session, claim)
        if run is None:
            return False
        dumped: dict[str, Any] = scores[question.id].model_dump(mode="json")
        evaluation.save_scores(session, run.id, question.id, dumped)
        _step_done(run, steps, summarize_answers([(q, scores[q.id]) for q in questions]))
        session.commit()
        return True


# --- The state of the run. Every function here is one short transaction. ---


def _claim(run_id: uuid.UUID) -> Claim | None:
    with Session(get_engine()) as session:
        run = evaluation.get_locked(session, run_id)
        if run is None or run.status not in evaluation.ACTIVE:
            logger.info("evaluation_skipped", reason=run.status if run else "deleted")
            return None
        now = datetime.now(UTC)
        if run.status == "processing" and run.next_check_at > now:
            # A second message for the same run. Two at once would falsify the times.
            logger.info("evaluation_skipped", reason="running")
            return None
        if run.settings != describe_settings() or run.git_commit != get_settings().git_commit:
            _finish(run, "SETTINGS_CHANGED")
            session.commit()
            return None
        if run.failures >= MAX_FAILURES:
            # Every start ended without a word, so this one probably crashes the worker.
            _finish(run, "EVALUATION_FAILED")
            session.commit()
            logger.error("evaluation_gave_up", attempts=run.attempts)
            return None
        run.attempts += 1
        run.failures += 1
        run.status = "processing"
        run.next_check_at = now + WORK_PATIENCE
        claim = Claim(
            run_id=run.id,
            attempt=run.attempts,
            kind=run.kind,  # type: ignore[arg-type]
            method=run.method,  # type: ignore[arg-type]
            with_judge=run.with_judge,
        )
        session.commit()
        return claim


def _get_current(session: Session, claim: Claim) -> EvaluationRun | None:
    """Lock the run, but only if this attempt may still write its result."""
    run = evaluation.get_locked(session, claim.run_id)
    if run and run.status == "processing" and run.attempts == claim.attempt:
        return run
    logger.info("evaluation_discarded", attempt=claim.attempt)
    return None


def _step_done(run: EvaluationRun, steps_done: int, summary: Summary) -> None:
    run.steps_done = steps_done
    run.summary = summary.model_dump(mode="json")
    run.failures = 0
    run.next_check_at = datetime.now(UTC) + WORK_PATIENCE


def _hand_back(claim: Claim) -> None:
    with Session(get_engine()) as session:
        run = _get_current(session, claim)
        if run is None:
            return
        run.status = "pending"
        run.next_check_at = datetime.now(UTC) + QUEUE_PATIENCE
        session.commit()
    # If this fails, the timer finds the run later.
    queue.send_evaluate(claim.run_id)


def _finish_run(claim: Claim) -> None:
    with Session(get_engine()) as session:
        run = _get_current(session, claim)
        if run is None:
            return
        _finish(run, None)
        logger.info("evaluation_finished", kind=run.kind, steps=run.steps_total)
        session.commit()


def _wait_or_give_up(claim: Claim, error_code: str) -> None:
    with Session(get_engine()) as session:
        run = _get_current(session, claim)
        if run is None:
            return
        if run.failures < MAX_FAILURES:
            run.status = "pending"
            delay = RETRY_DELAYS[max(run.failures, 1) - 1]
            run.next_check_at = datetime.now(UTC) + delay
        else:
            _finish(run, error_code)
        logger.warning(
            "evaluation_interrupted",
            error_code=error_code,
            status=run.status,
            steps_done=run.steps_done,
        )
        session.commit()


def _finish(run: EvaluationRun, error_code: str | None) -> None:
    run.status = "failed" if error_code else "completed"
    run.error_code = error_code
    run.finished_at = datetime.now(UTC)


def requeue_overdue() -> int:
    """Runs every minute. Also starts the next attempt after a failure."""
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        overdue = evaluation.list_overdue(session, now)
        for run in overdue:
            queue.send_evaluate(run.id)
            run.status = "pending"  # Its worker is dead, so the next one may start.
            run.next_check_at = now + QUEUE_PATIENCE
        session.commit()
    if overdue:
        logger.warning("evaluation_requeued", count=len(overdue))
    return len(overdue)
