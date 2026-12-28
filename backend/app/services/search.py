"""Finds the chunks whose meaning is closest to a question."""

import uuid
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.providers import embeddings
from app.repositories import chunks, documents
from app.repositories.chunks import SearchHit
from app.services.documents import not_found


def search(
    session: Session,
    user_id: uuid.UUID,
    question: str,
    *,
    document_ids: Sequence[uuid.UUID] | None,
    limit: int,
) -> list[SearchHit]:
    """Search all documents of this student, or only the selected ones."""
    if document_ids is not None:
        _check_selection(session, user_id, set(document_ids))
    session.commit()  # Do not hold a database connection while the model works.
    vector = embeddings.embed_query(question)
    return chunks.search(session, user_id, vector, document_ids=document_ids, limit=limit)


def _check_selection(session: Session, user_id: uuid.UUID, document_ids: set[uuid.UUID]) -> None:
    # Without this check, "nothing found" could really mean "we did not look there".
    statuses = documents.get_statuses(session, user_id, document_ids)
    if len(statuses) != len(document_ids):
        raise not_found()
    if any(status != "completed" for status in statuses):
        raise AppError(
            "DOCUMENT_NOT_READY", "A selected document is not processed yet, or it failed.", 409
        )
