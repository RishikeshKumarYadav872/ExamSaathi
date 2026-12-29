"""Rules for starting and reading measurements. The work happens in evaluation_work.py."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

import structlog
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.evaluation.dataset import Question, load_dataset
from app.evaluation.library import Method
from app.evaluation.runner import describe_settings
from app.models import EvaluationRun
from app.repositories import evaluation
from app.worker import queue

logger = structlog.get_logger()

Kind = Literal["search", "answers"]

# How long a queued run may wait for a worker before we queue it again.
QUEUE_PATIENCE = timedelta(minutes=10)

FAILURE_MESSAGES = {
    "MODEL_UNAVAILABLE": "The AI service is busy, or today's limit is used up. The results so"
    " far are saved. Continue later.",
    "SETTINGS_CHANGED": "The models, settings, questions or code changed, so the rest would not"
    " fit the first part. Start a new measurement.",
    "EVALUATION_FAILED": "Something went wrong. The results so far are saved.",
}


def questions_for(kind: Kind) -> list[Question]:
    questions = load_dataset().questions
    # Nobody can find the right passage for a question that has no answer.
    return [q for q in questions if q.evidence] if kind == "search" else questions


def create(
    session: Session, kind: Kind, *, method: Method | None, with_judge: bool
) -> EvaluationRun:
    _check_nothing_runs(session)
    # Search is quick, so it is one step. With the judge, every question has two.
    steps = 1 if kind == "search" else len(questions_for(kind)) * (2 if with_judge else 1)
    run = EvaluationRun(
        kind=kind,
        method=method,
        with_judge=with_judge,
        settings=describe_settings(),
        git_commit=get_settings().git_commit,
        steps_total=steps,
        next_check_at=datetime.now(UTC) + QUEUE_PATIENCE,
    )
    session.add(run)
    session.commit()
    logger.info("evaluation_requested", run_id=str(run.id), kind=kind)
    _submit(session, run)
    return run


def resume(session: Session, run_id: uuid.UUID) -> EvaluationRun:
    _check_nothing_runs(session)
    run = evaluation.get_locked(session, run_id)
    if run is None:
        raise _not_found()
    if run.status != "failed":
        raise AppError("NOT_INTERRUPTED", "This measurement is already finished.", 409)
    run.status = "pending"
    run.error_code = None
    run.finished_at = None
    run.failures = 0
    run.next_check_at = datetime.now(UTC) + QUEUE_PATIENCE
    session.commit()
    _submit(session, run)
    return run


def get(session: Session, run_id: uuid.UUID) -> EvaluationRun:
    run = evaluation.get(session, run_id)
    if run is None:
        raise _not_found()
    return run


def _check_nothing_runs(session: Session) -> None:
    # Two at the same time would slow each other down, and that would falsify the times.
    evaluation.lock_starting(session)
    if evaluation.has_active(session):
        raise AppError("EVALUATION_RUNNING", "Another measurement is still running.", 409)


def _submit(session: Session, run: EvaluationRun) -> None:
    try:
        queue.send_evaluate(run.id)
    except Exception as exc:
        # The run is saved, so the timer finds it as soon as the queue works again.
        logger.error("evaluation_not_queued", run_id=str(run.id), error_type=type(exc).__name__)
        run.next_check_at = datetime.now(UTC)
        session.commit()


def _not_found() -> AppError:
    return AppError("EVALUATION_NOT_FOUND", "This measurement does not exist.", 404)
