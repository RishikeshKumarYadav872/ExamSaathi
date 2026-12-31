"""Makes study material step by step. Runs in the study worker.

It follows the same rules as processing.py: claim the job, work without a database connection,
and save only if this attempt is still the current one. New here: every step is saved on its
own. If Gemini is busy after 17 of 20 parts, the next attempt continues with part 18, and the
calls for the first 17 are not paid twice.
"""

import traceback
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_engine
from app.models import StudyItem, StudyMaterial
from app.providers.llm import LanguageModel, LlmUnavailable, get_study_llm
from app.repositories import chunks, documents, study
from app.services import search
from app.services.model_calls import Usage
from app.services.study import QUEUE_PATIENCE
from app.services.study_content import StudyContent, StudyKind, read_content
from app.services.study_plan import POINTS_IN_OVERVIEW, Plan, Position, make_plan
from app.services.study_writing import StudyPassage, choose_best, compare, write_part
from app.worker import queue

logger = structlog.get_logger()

# Waiting time after failures in a row. A step that works sets the count back to zero. The free
# limits of Gemini count calls per minute, so waiting a minute often helps.
RETRY_DELAYS = (timedelta(minutes=1), timedelta(minutes=2), timedelta(minutes=5))
MAX_FAILURES = len(RETRY_DELAYS) + 1
# With the free calls of a day used up, Google tells us how long to wait. Never believe more.
LONGEST_WAIT = timedelta(days=1)
# Their clock and ours can differ a little.
WAIT_RESERVE = timedelta(minutes=1)
# A worker that did not report for this long is dead. Longer than the longest step: three calls,
# each tried twice by us and three times by llm.py, with a time limit of a minute.
WORK_PATIENCE = timedelta(minutes=20)
# For each document in a comparison.
COMPARED_PASSAGES = 6


@dataclass(frozen=True)
class Claim:
    material_id: uuid.UUID
    user_id: uuid.UUID
    attempt: int
    kind: StudyKind
    document_ids: list[uuid.UUID]
    pages: tuple[int, int] | None
    question_count: int | None
    topic: str | None
    plan: Plan | None
    steps_done: int


def make(material_id: uuid.UUID) -> None:
    claim = _claim(material_id)
    if claim is None:
        return
    usage = Usage()
    try:
        llm = get_study_llm()
        plan = claim.plan or _start(claim)
        if plan is None:
            return
        for step in range(claim.steps_done, plan.steps):
            if step == len(plan.parts) and plan.choose_best:
                is_saved = _keep_best(claim, llm, usage, step)
            else:
                section, contents = _write(claim, llm, usage, plan, step)
                is_saved = _save_step(claim, usage, step, section, contents)
            if not is_saved:
                return  # Deleted, or another worker took over. The rest would be wasted.
            usage = Usage()  # Saved. A later failure must not count it again.
        _complete(claim)
    except LlmUnavailable as exc:
        asked = timedelta(seconds=exc.wait_seconds) if exc.limit_reached else timedelta()
        _wait_or_give_up(claim, usage, "MODEL_UNAVAILABLE", asked)
    except Exception as exc:
        # Not the message: it can repeat the student's text.
        logger.error(
            "study_error",
            attempt=claim.attempt,
            error_type=type(exc).__name__,
            stack="".join(traceback.format_tb(exc.__traceback__)),
        )
        _wait_or_give_up(claim, usage, "STUDY_FAILED")


def _write(
    claim: Claim, llm: LanguageModel, usage: Usage, plan: Plan, step: int
) -> tuple[int, Sequence[StudyContent]]:
    if claim.kind == "comparison":
        found = _search_topic(claim)
        return 0, compare(llm, usage, claim.topic or "", found) if len(found) > 1 else []
    part = plan.parts[step]
    with Session(get_engine()) as session:
        passages = chunks.load_passages(
            session, claim.user_id, claim.document_ids[0], part.first_chunk, part.last_chunk
        )
    if not passages:  # The document was deleted a moment ago.
        return part.section, []
    return part.section, write_part(llm, usage, claim.kind, passages, part.wanted)


def _search_topic(claim: Claim) -> list[Sequence[StudyPassage]]:
    """Each document on its own. A search in all of them could return only the longest one."""
    with Session(get_engine()) as session:
        found: list[Sequence[StudyPassage]] = [
            search.search(
                session,
                claim.user_id,
                claim.topic or "",
                document_ids=[document_id],
                limit=COMPARED_PASSAGES,
            )
            for document_id in claim.document_ids
        ]
    return [passages for passages in found if passages]


# --- Saving. Every function here is one short transaction. ---


def _claim(material_id: uuid.UUID) -> Claim | None:
    with Session(get_engine()) as session:
        material = study.get_locked(session, material_id)
        if material is None or material.status not in study.ACTIVE:
            logger.info("study_skipped", reason=material.status if material else "deleted")
            return None
        now = datetime.now(UTC)
        if material.status == "processing" and material.next_check_at > now:
            # A long wait in the queue leaves several messages for one material. Another process
            # is working on it already, and a second one would pay every call twice.
            logger.info("study_skipped", reason="running")
            return None
        if material.failures >= MAX_FAILURES:
            # Every start ended without a word, so this one probably crashes the worker.
            _finish(material, "STUDY_FAILED")
            session.commit()
            logger.error("study_gave_up", attempts=material.attempts)
            return None
        material.attempts += 1
        material.failures += 1
        material.status = "processing"
        material.next_check_at = now + WORK_PATIENCE
        pages = (
            (material.first_page, material.last_page)
            if material.first_page is not None and material.last_page is not None
            else None
        )
        claim = Claim(
            material_id=material.id,
            user_id=material.user_id,
            attempt=material.attempts,
            kind=material.kind,  # type: ignore[arg-type]
            document_ids=[document.id for document in material.documents],
            pages=pages,
            question_count=material.question_count,
            topic=material.topic,
            plan=Plan.model_validate(material.plan) if material.plan else None,
            steps_done=material.steps_done,
        )
        session.commit()
        return claim


def _get_current(session: Session, claim: Claim) -> StudyMaterial | None:
    """Lock the material, but only if this attempt may still write its result."""
    material = study.get_locked(session, claim.material_id)
    if material and material.status == "processing" and material.attempts == claim.attempt:
        return material
    logger.info("study_discarded", attempt=claim.attempt)
    return None


def _start(claim: Claim) -> Plan | None:
    """Decide once what to read, and store it."""
    with Session(get_engine()) as session:
        material = _get_current(session, claim)
        if material is None:
            return None
        if claim.kind == "comparison":
            plan = Plan(sections=[], parts=[])
        else:
            document = documents.get(session, claim.user_id, claim.document_ids[0])
            positions = chunks.list_positions(
                session, claim.user_id, claim.document_ids[0], claim.pages
            )
            settings = get_settings()
            plan = make_plan(
                claim.kind,
                [Position(*position) for position in positions],
                (document and document.chapters) or [],
                question_count=claim.question_count,
                part_size=settings.study_part_passages,
                max_parts=settings.study_max_parts,
            )
        material.plan = plan.model_dump()
        material.steps_done = 0
        material.steps_total = plan.steps
        session.commit()
        return plan


def _save_step(
    claim: Claim, usage: Usage, step: int, section: int, contents: Sequence[StudyContent]
) -> bool:
    """False if the result is no longer wanted."""
    with Session(get_engine()) as session:
        material = _get_current(session, claim)
        if material is None:
            return False
        session.add_all(
            StudyItem(
                material_id=material.id,
                step=step,
                position=position,
                section=section,
                content=content.model_dump(mode="json"),
            )
            for position, content in enumerate(contents)
        )
        _step_done(material, usage, step)
        session.commit()
        return True


def _keep_best(claim: Claim, llm: LanguageModel, usage: Usage, step: int) -> bool:
    """The last step of an overview: of all facts, keep the most important ones."""
    with Session(get_engine()) as session:
        material = _get_current(session, claim)
        if material is None:
            return False
        items = study.list_items(session, material)
        points = [(item.id, read_content.validate_python(item.content)) for item in items]
    kept = choose_best(
        llm, usage, [p.text for _, p in points if p.type == "point"], POINTS_IN_OVERVIEW
    )
    with Session(get_engine()) as session:
        material = _get_current(session, claim)
        if material is None:
            return False
        study.delete_items(
            session, material, [id_ for n, (id_, _) in enumerate(points) if n not in kept]
        )
        _step_done(material, usage, step)
        session.commit()
        return True


def _step_done(material: StudyMaterial, usage: Usage, step: int) -> None:
    material.steps_done = step + 1
    material.failures = 0
    material.next_check_at = datetime.now(UTC) + WORK_PATIENCE
    _add_usage(material, usage)


def _complete(claim: Claim) -> None:
    with Session(get_engine()) as session:
        material = _get_current(session, claim)
        if material is None:
            return
        items = len(study.list_items(session, material))
        _finish(material, None if items else "NOTHING_SUPPORTED")
        logger.info(
            "study_finished",
            kind=material.kind,
            status=material.status,
            items=items,
            steps=material.steps_total,
            model=material.model,
            input_tokens=material.input_tokens,
            output_tokens=material.output_tokens,
        )
        session.commit()


def _wait_or_give_up(
    claim: Claim, usage: Usage, error_code: str, asked: timedelta = timedelta()
) -> None:
    with Session(get_engine()) as session:
        material = _get_current(session, claim)
        if material is None:
            return
        _add_usage(material, usage)
        if material.failures < MAX_FAILURES:
            material.status = "pending"
            delay = RETRY_DELAYS[max(material.failures, 1) - 1]
            if asked > delay:
                delay = min(asked + WAIT_RESERVE, LONGEST_WAIT)
            material.next_check_at = datetime.now(UTC) + delay
        else:
            _finish(material, error_code)
        logger.warning(
            "study_interrupted",
            error_code=error_code,
            status=material.status,
            steps_done=material.steps_done,
        )
        session.commit()


def _finish(material: StudyMaterial, error_code: str | None) -> None:
    material.status = "failed" if error_code else "completed"
    material.error_code = error_code
    material.finished_at = datetime.now(UTC)


def _add_usage(material: StudyMaterial, usage: Usage) -> None:
    material.model = usage.model or material.model
    material.input_tokens += usage.input_tokens
    material.output_tokens += usage.output_tokens


def requeue_overdue() -> int:
    """Runs every minute, like for documents. Also starts the next attempt after a failure."""
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        overdue = study.list_overdue(session, now, limit=100)
        for material in overdue:
            queue.send_make_study_material(material.id)
            material.status = "pending"  # Its worker is dead, so the next one may start.
            material.next_check_at = now + QUEUE_PATIENCE
        session.commit()
    if overdue:
        logger.warning("study_requeued", count=len(overdue))
    return len(overdue)
