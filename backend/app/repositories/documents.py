"""Database queries for documents.

Every function needs a user_id. Forgetting it is an error in the code, not a data leak.
"""

import uuid
from collections.abc import Collection, Sequence

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import Document, MessageCitation


def get(
    session: Session, user_id: uuid.UUID, document_id: uuid.UUID, *, lock: bool = False
) -> Document | None:
    query = select(Document).where(Document.id == document_id, Document.user_id == user_id)
    if lock:
        query = query.with_for_update(key_share=True).execution_options(populate_existing=True)
    return session.scalars(query).one_or_none()


def get_by_hash(session: Session, user_id: uuid.UUID, sha256: str) -> Document | None:
    query = select(Document).where(Document.user_id == user_id, Document.sha256 == sha256)
    return session.scalars(query).one_or_none()


def count(session: Session, user_id: uuid.UUID, status: str | None = None) -> int:
    query = select(func.count()).select_from(Document).where(Document.user_id == user_id)
    if status:
        query = query.where(Document.status == status)
    return session.scalar(query) or 0


def list_page(
    session: Session, user_id: uuid.UUID, *, status: str | None, limit: int, offset: int
) -> Sequence[Document]:
    query = select(Document).where(Document.user_id == user_id)
    if status:
        query = query.where(Document.status == status)
    # The ID breaks ties, so no document appears on two pages.
    query = query.order_by(Document.created_at.desc(), Document.id.desc())
    return session.scalars(query.limit(limit).offset(offset)).all()


def lock_existing(
    session: Session, user_id: uuid.UUID, document_ids: Collection[uuid.UUID]
) -> set[uuid.UUID]:
    """Those that still exist. Deleting one of them has to wait until the caller commits."""
    query = (
        select(Document.id)
        .where(Document.user_id == user_id, Document.id.in_(document_ids))
        .order_by(Document.id)
        .with_for_update(read=True)
    )
    return set(session.scalars(query))


def list_storage_keys(session: Session, user_id: uuid.UUID) -> Sequence[str]:
    return session.scalars(select(Document.storage_key).where(Document.user_id == user_id)).all()


def existing_storage_keys(session: Session, storage_keys: Collection[str]) -> set[str]:
    """Which of these files belong to a document. Only for the worker: it looks at all users."""
    query = select(Document.storage_key).where(Document.storage_key.in_(storage_keys))
    return set(session.scalars(query))


def erase_excerpts(session: Session, document: Document) -> None:
    """Remove the text of this document from old answers' citations."""
    session.execute(
        update(MessageCitation)
        .where(MessageCitation.document_id == document.id)
        .values(excerpt=None)
    )


def get_statuses(
    session: Session, user_id: uuid.UUID, document_ids: Collection[uuid.UUID]
) -> Sequence[str]:
    """One status for each of these documents that exists and belongs to this user."""
    query = select(Document.status).where(
        Document.user_id == user_id, Document.id.in_(document_ids)
    )
    return session.scalars(query).all()
