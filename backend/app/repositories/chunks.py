"""Database queries for chunks. Reading always needs a user_id."""

import uuid
from collections.abc import Sequence
from typing import NamedTuple

from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from app.ingestion.types import Chunk
from app.models import Document, DocumentChunk
from app.providers.embeddings import MODEL_NAME, Vectors


class SearchHit(NamedTuple):
    document_id: uuid.UUID
    document_name: str
    page_number: int
    content: str
    similarity: float


def replace(
    session: Session, document: Document, chunks: Sequence[Chunk], vectors: Vectors
) -> None:
    """Swap all chunks of a document. The caller commits, so it is all or nothing."""
    session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
    rows = [
        {
            "document_id": document.id,
            "user_id": document.user_id,
            "page_number": chunk.page_number,
            "chunk_index": index,
            "content": chunk.content,
            "token_count": chunk.token_count,
            "embedding": vector,
            "embedding_model": MODEL_NAME,
        }
        for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
    ]
    session.execute(insert(DocumentChunk), rows)


def list_page(
    session: Session, user_id: uuid.UUID, document_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[Sequence[DocumentChunk], int]:
    mine = (DocumentChunk.user_id == user_id, DocumentChunk.document_id == document_id)
    query = select(DocumentChunk).where(*mine).order_by(DocumentChunk.chunk_index)
    total = session.scalar(select(func.count()).select_from(DocumentChunk).where(*mine))
    return session.scalars(query.limit(limit).offset(offset)).all(), total or 0


def any_searchable(session: Session, user_id: uuid.UUID) -> bool:
    query = select(DocumentChunk.id).where(
        DocumentChunk.user_id == user_id, DocumentChunk.embedding_model == MODEL_NAME
    )
    return session.scalars(query.limit(1)).first() is not None


def search(
    session: Session,
    user_id: uuid.UUID,
    question_vector: Vectors,
    *,
    document_ids: Sequence[uuid.UUID] | None,
    limit: int,
) -> list[SearchHit]:
    """The chunks closest to the question, best first."""
    distance = DocumentChunk.embedding.cosine_distance(question_vector)
    query = (
        select(
            DocumentChunk.document_id,
            Document.display_name,
            DocumentChunk.page_number,
            DocumentChunk.content,
            1 - distance,
        )
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(DocumentChunk.user_id == user_id, DocumentChunk.embedding_model == MODEL_NAME)
        # The ID breaks ties, so the same question always gives the same order.
        .order_by(distance, DocumentChunk.id)
        .limit(limit)
    )
    if document_ids is not None:
        query = query.where(DocumentChunk.document_id.in_(document_ids))
    return [SearchHit(*row) for row in session.execute(query)]
