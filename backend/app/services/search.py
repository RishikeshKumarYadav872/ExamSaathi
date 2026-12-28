"""Finds the passages that fit a question best.

Two searches complete each other. Search by meaning understands other wording. Keyword search
finds exact names and codes, such as "CS-204".
"""

import uuid
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.ingestion.words import split_words
from app.providers import embeddings
from app.repositories import chunks, documents
from app.repositories.chunks import SearchHit
from app.services.documents import not_found
from app.services.ranking import best_first, bm25, fuse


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
        check_selection(session, user_id, set(document_ids))
    session.commit()  # Do not hold a database connection while the model works.
    vector = embeddings.embed_query(question)

    settings = get_settings()
    candidates = settings.search_candidates
    rankings = [  # Search by meaning first: it decides ties, and alone it was the better one.
        chunks.nearest(session, user_id, vector, document_ids=document_ids, limit=candidates)
    ]
    if settings.keyword_search:
        rankings.append(_by_keywords(session, user_id, question, document_ids, candidates))
    best = fuse(rankings, settings.rrf_constant)[:limit]
    return chunks.load_hits(session, user_id, vector, best)


def _by_keywords(
    session: Session,
    user_id: uuid.UUID,
    question: str,
    document_ids: Sequence[uuid.UUID] | None,
    limit: int,
) -> list[uuid.UUID]:
    words = set(split_words(question))
    matches = chunks.count_words(session, user_id, words, document_ids=document_ids)
    if not matches:
        return []
    total, average = chunks.count_and_average_length(session, user_id, document_ids=document_ids)
    return best_first(bm25(matches, total_chunks=total, average_length=average), limit)


def check_selection(session: Session, user_id: uuid.UUID, document_ids: set[uuid.UUID]) -> None:
    # Without this check, "nothing found" could really mean "we did not look there".
    statuses = documents.get_statuses(session, user_id, document_ids)
    if len(statuses) != len(document_ids):
        raise not_found()
    if any(status != "completed" for status in statuses):
        raise AppError(
            "DOCUMENT_NOT_READY", "A selected document is not processed yet, or it failed.", 409
        )
