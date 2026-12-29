"""Rules for study material: what a student may ask for, see and delete.

The work itself happens in study_work.py.
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.models import StudyItem, StudyMaterial, StudyMaterialDocument
from app.repositories import chunks, documents, study, users
from app.services import search
from app.services.study_content import StudyKind
from app.worker import queue

logger = structlog.get_logger()

# Each summary can cost 50 calls to the language model.
MAX_ACTIVE = 3
MAX_MATERIALS = 200
# How long a queued material may wait for a worker before we queue it again.
QUEUE_PATIENCE = timedelta(minutes=10)

FAILURE_MESSAGES = {
    "MODEL_UNAVAILABLE": "The AI service is busy, or today's limit is used up. Try again later."
    " It continues where it stopped.",
    "NOTHING_SUPPORTED": "We could not write anything here that your documents clearly support."
    " Try other pages or another topic.",
    "STUDY_FAILED": "Something went wrong on our side. Please try again.",
}


def create(
    session: Session,
    user_id: uuid.UUID,
    kind: StudyKind,
    document_ids: Sequence[uuid.UUID],
    *,
    pages: tuple[int, int] | None = None,
    question_count: int | None = None,
    topic: str | None = None,
) -> StudyMaterial:
    """Save what the student wants. All problems we can know now are errors now."""
    # One at a time for each student. Otherwise two requests could both see two running ones.
    users.get_locked(session, user_id)
    if study.count(session, user_id, only_active=True) >= MAX_ACTIVE:
        raise AppError(
            "TOO_MANY_RUNNING", "Wait until one of your running materials is finished.", 409
        )
    if study.count(session, user_id) >= MAX_MATERIALS:
        raise AppError(
            "MATERIAL_LIMIT_REACHED",
            f"You can keep up to {MAX_MATERIALS} study materials. Delete one to make another.",
            409,
        )
    # Locked, so that none of them can be deleted before we have saved the connection to it.
    documents.lock_existing(session, user_id, document_ids)
    search.check_selection(session, user_id, set(document_ids))
    if kind != "comparison":
        _check_length(session, user_id, kind, document_ids[0], pages)

    first_page, last_page = pages or (None, None)
    material = StudyMaterial(
        user_id=user_id,
        kind=kind,
        topic=topic,
        first_page=first_page,
        last_page=last_page,
        question_count=question_count,
        next_check_at=datetime.now(UTC) + QUEUE_PATIENCE,
    )
    session.add(material)
    session.flush()
    session.add_all(
        StudyMaterialDocument(
            material_id=material.id, document_id=document_id, user_id=user_id, position=position
        )
        for position, document_id in enumerate(document_ids)
    )
    session.commit()
    logger.info("study_requested", material_id=str(material.id), kind=kind)
    _submit(session, material)
    return get(session, user_id, material.id)


def _check_length(
    session: Session,
    user_id: uuid.UUID,
    kind: StudyKind,
    document_id: uuid.UUID,
    pages: tuple[int, int] | None,
) -> None:
    passages = len(chunks.list_positions(session, user_id, document_id, pages))
    if passages == 0:
        raise AppError("NO_TEXT_ON_PAGES", "These pages contain no text that we can read.", 422)
    settings = get_settings()
    # A quiz reads only as many parts as it needs. A summary has to read everything.
    if kind in ("overview", "chapters", "notes"):
        limit = settings.study_part_passages * settings.study_max_parts
        if passages > limit:
            percent = limit * 100 // passages
            raise AppError(
                "TOO_LONG",
                "This is too much text for one summary. Choose fewer pages: about"
                f" {percent}% of these are possible.",
                422,
            )


def _submit(session: Session, material: StudyMaterial) -> None:
    try:
        queue.send_make_study_material(material.id)
    except Exception as exc:  # It is saved, so the timer will queue it again.
        logger.warning(
            "study_not_queued", material_id=str(material.id), error_type=type(exc).__name__
        )
        material.next_check_at = datetime.now(UTC)
        session.commit()


def get(session: Session, user_id: uuid.UUID, material_id: uuid.UUID) -> StudyMaterial:
    material = study.get(session, user_id, material_id)
    if material is None:
        raise _not_found()
    return material


def list_items(session: Session, material: StudyMaterial) -> Sequence[StudyItem]:
    """Only of finished material. Before that, facts can still be removed."""
    return study.list_items(session, material) if material.status == "completed" else []


def list_page(
    session: Session,
    user_id: uuid.UUID,
    *,
    document_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> tuple[Sequence[StudyMaterial], int]:
    return study.list_page(session, user_id, document_id=document_id, limit=limit, offset=offset)


def retry(session: Session, user_id: uuid.UUID, material_id: uuid.UUID) -> StudyMaterial:
    # Locked, so two clicks at the same moment cannot start it twice.
    users.get_locked(session, user_id)
    material = study.get(session, user_id, material_id, lock=True)
    if material is None:
        raise _not_found()
    if material.status != "failed":
        raise AppError("MATERIAL_NOT_FAILED", "Only failed material can be tried again.", 409)
    if study.count(session, user_id, only_active=True) >= MAX_ACTIVE:
        raise AppError(
            "TOO_MANY_RUNNING", "Wait until one of your running materials is finished.", 409
        )
    if material.error_code == "NOTHING_SUPPORTED":
        material.plan = None  # Everything was read already, so start from the beginning.
        material.steps_done = 0
    material.status = "pending"
    material.error_code = None
    material.finished_at = None
    material.failures = 0
    material.next_check_at = datetime.now(UTC) + QUEUE_PATIENCE
    session.commit()
    _submit(session, material)
    return material


def delete(session: Session, user_id: uuid.UUID, material_id: uuid.UUID) -> None:
    """Also stops the work: a worker saves nothing for material that is gone."""
    material = study.get(session, user_id, material_id, lock=True)
    if material is None:
        raise _not_found()
    session.delete(material)
    session.commit()


def _not_found() -> AppError:
    return AppError("MATERIAL_NOT_FOUND", "This study material does not exist.", 404)
