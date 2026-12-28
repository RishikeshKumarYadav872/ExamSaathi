"""Database queries for chunks. Reading always needs a user_id."""

import uuid
from collections.abc import Iterable, Sequence

from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from app.ingestion.types import Chunk
from app.models import Document, DocumentChunk


def replace(session: Session, document: Document, chunks: Iterable[Chunk]) -> None:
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
        }
        for index, chunk in enumerate(chunks)
    ]
    session.execute(insert(DocumentChunk), rows)


def list_page(
    session: Session, user_id: uuid.UUID, document_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[Sequence[DocumentChunk], int]:
    mine = (DocumentChunk.user_id == user_id, DocumentChunk.document_id == document_id)
    query = select(DocumentChunk).where(*mine).order_by(DocumentChunk.chunk_index)
    total = session.scalar(select(func.count()).select_from(DocumentChunk).where(*mine))
    return session.scalars(query.limit(limit).offset(offset)).all(), total or 0
