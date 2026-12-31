"""Finds the passages that fit a question best.

1. Two searches complete each other. Search by meaning understands other wording. Keyword
   search finds exact names and codes, such as "CS-204".
2. A slower and more exact model reads the best results again and helps to order them.
"""

import uuid
from collections.abc import Sequence

import structlog
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.ingestion.words import split_words
from app.providers import embeddings, reranker
from app.repositories import chunks, documents
from app.repositories.chunks import PagePassage, SearchHit
from app.services.documents import not_found
from app.services.page_breaks import add_other_halves, neighbours
from app.services.ranking import best_first, bm25, fuse

logger = structlog.get_logger()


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
    best = fuse(rankings, settings.rrf_constant)[: max(limit, settings.rerank_candidates)]
    hits = chunks.load_hits(session, user_id, vector, best)
    session.commit()  # The second model also takes time.
    return rerank(question, hits, settings.rerank_candidates)[:limit]


def search_whole_sentences(
    session: Session,
    user_id: uuid.UUID,
    question: str,
    *,
    document_ids: Sequence[uuid.UUID] | None,
    limit: int,
) -> list[SearchHit | PagePassage]:
    """For writing. It can return more than the limit: the other halves of cut sentences."""
    hits = search(session, user_id, question, document_ids=document_ids, limit=limit)
    around = chunks.load_at(session, user_id, neighbours(hits))
    session.commit()  # Writing takes seconds.
    return add_other_halves(hits, around)


def rerank(question: str, hits: list[SearchHit], candidates: int) -> list[SearchHit]:
    """Put the first ones in a better order. The rest keep their places behind them.

    The model does not decide alone. It is good at meaning but bad at codes: it does not see
    that "E61" is "E-61", and pushed the right page away. So its order and the order of the
    search are combined (measured in docs/06-testing-evaluation.md).
    """
    first, rest = hits[:candidates], hits[candidates:]
    try:
        scores = reranker.score(question, [hit.content for hit in first])
    except reranker.RerankerBusy:
        logger.warning("rerank_skipped")
        return hits
    except Exception as exc:
        # A worse order is better than no answer. The error can contain the student's text.
        logger.error("rerank_failed", error_type=type(exc).__name__)
        return hits
    places = range(len(first))
    by_model = sorted(places, key=lambda i: -scores[i])
    order = fuse([by_model, places], get_settings().rrf_constant)
    return [first[i] for i in order] + rest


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
