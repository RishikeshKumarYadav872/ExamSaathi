"""Database queries for study material. Those for students always need a user_id."""

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Document, StudyItem, StudyMaterial, StudyMaterialDocument

ACTIVE = ("pending", "processing")


def get(
    session: Session, user_id: uuid.UUID, material_id: uuid.UUID, *, lock: bool = False
) -> StudyMaterial | None:
    query = (
        select(StudyMaterial)
        .where(StudyMaterial.id == material_id, StudyMaterial.user_id == user_id)
        .options(selectinload(StudyMaterial.documents))
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return session.scalars(query).one_or_none()


def list_page(
    session: Session,
    user_id: uuid.UUID,
    *,
    document_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> tuple[Sequence[StudyMaterial], int]:
    conditions = [StudyMaterial.user_id == user_id]
    if document_id is not None:
        conditions.append(
            StudyMaterial.id.in_(
                select(StudyMaterialDocument.material_id).where(
                    StudyMaterialDocument.document_id == document_id
                )
            )
        )
    query = (
        select(StudyMaterial)
        .where(*conditions)
        # The ID breaks ties, so nothing appears on two pages.
        .order_by(StudyMaterial.created_at.desc(), StudyMaterial.id.desc())
        .limit(limit)
        .offset(offset)
        .options(selectinload(StudyMaterial.documents))
    )
    total = session.scalar(select(func.count()).select_from(StudyMaterial).where(*conditions))
    return session.scalars(query).all(), total or 0


def count(session: Session, user_id: uuid.UUID, *, only_active: bool = False) -> int:
    query = select(func.count()).select_from(StudyMaterial).where(StudyMaterial.user_id == user_id)
    if only_active:
        query = query.where(StudyMaterial.status.in_(ACTIVE))
    return session.scalar(query) or 0


def list_items(session: Session, material: StudyMaterial) -> Sequence[StudyItem]:
    query = (
        select(StudyItem)
        .where(StudyItem.material_id == material.id)
        .order_by(StudyItem.step, StudyItem.position)
    )
    return session.scalars(query).all()


def delete_made_from(session: Session, document: Document) -> None:
    """Its text came from this document, so it goes together with it."""
    made_from_it = select(StudyMaterialDocument.material_id).where(
        StudyMaterialDocument.document_id == document.id
    )
    session.execute(delete(StudyMaterial).where(StudyMaterial.id.in_(made_from_it)))


# --- For the worker, which has no logged-in user ---


def get_locked(session: Session, material_id: uuid.UUID) -> StudyMaterial | None:
    query = select(StudyMaterial).where(StudyMaterial.id == material_id)
    query = query.with_for_update().execution_options(populate_existing=True)
    return session.scalars(query).one_or_none()


def list_overdue(session: Session, now: datetime, limit: int) -> Sequence[StudyMaterial]:
    query = (
        select(StudyMaterial)
        .where(StudyMaterial.status.in_(ACTIVE), StudyMaterial.next_check_at <= now)
        .order_by(StudyMaterial.next_check_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    return session.scalars(query).all()


def delete_items(session: Session, material: StudyMaterial, ids: Sequence[uuid.UUID]) -> None:
    session.execute(
        delete(StudyItem).where(StudyItem.material_id == material.id, StudyItem.id.in_(ids))
    )
