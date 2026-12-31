"""Database queries for chunks. Reading always needs a user_id."""

import uuid
from collections.abc import Collection, Sequence
from typing import NamedTuple

from sqlalchemy import ColumnElement, Text, any_, cast, delete, func, insert, select, tuple_
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session

from app.ingestion.types import Chunk
from app.ingestion.words import split_words
from app.models import Document, DocumentChunk
from app.providers.embeddings import MODEL_NAME, Vectors


class SearchHit(NamedTuple):
    document_id: uuid.UUID
    document_name: str
    page_number: int
    content: str
    similarity: float
    chunk_index: int

    @property
    def name(self) -> str:
        return self.document_name

    @property
    def place(self) -> tuple[uuid.UUID, int]:
        return self.document_id, self.page_number


class PagePassage(NamedTuple):
    """A chunk that was not searched for, but read in the order of the document."""

    document_id: uuid.UUID
    document_name: str
    page_number: int
    content: str

    @property
    def name(self) -> str:
        return self.document_name

    @property
    def place(self) -> tuple[uuid.UUID, int]:
        return self.document_id, self.page_number


class WordMatch(NamedTuple):
    """How often one word of a question is in one chunk."""

    chunk_id: uuid.UUID
    chunk_length: int
    word: str
    times: int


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
            "words": split_words(chunk.content),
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


def list_positions(
    session: Session, user_id: uuid.UUID, document_id: uuid.UUID, pages: tuple[int, int] | None
) -> list[tuple[int, int]]:
    """The index and page of every chunk, without its text, in the order of the document."""
    query = select(DocumentChunk.chunk_index, DocumentChunk.page_number).where(
        DocumentChunk.user_id == user_id, DocumentChunk.document_id == document_id
    )
    if pages is not None:
        query = query.where(DocumentChunk.page_number.between(*pages))
    rows = session.execute(query.order_by(DocumentChunk.chunk_index))
    return [(index, page) for index, page in rows]


def load_passages(
    session: Session, user_id: uuid.UUID, document_id: uuid.UUID, first: int, last: int
) -> list[PagePassage]:
    """The chunks from one index to another, in the order of the document."""
    query = (
        select(
            DocumentChunk.document_id,
            Document.display_name,
            DocumentChunk.page_number,
            DocumentChunk.content,
        )
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(
            DocumentChunk.user_id == user_id,
            DocumentChunk.document_id == document_id,
            DocumentChunk.chunk_index.between(first, last),
        )
        .order_by(DocumentChunk.chunk_index)
    )
    return [PagePassage(*row) for row in session.execute(query)]


def load_at(
    session: Session, user_id: uuid.UUID, positions: Collection[tuple[uuid.UUID, int]]
) -> dict[tuple[uuid.UUID, int], PagePassage]:
    """The chunks at these places. A place that does not exist is left out."""
    query = (
        select(
            DocumentChunk.chunk_index,
            DocumentChunk.document_id,
            Document.display_name,
            DocumentChunk.page_number,
            DocumentChunk.content,
        )
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(
            DocumentChunk.user_id == user_id,
            tuple_(DocumentChunk.document_id, DocumentChunk.chunk_index).in_(positions),
        )
    )
    return {(row[1], row[0]): PagePassage(*row[1:]) for row in session.execute(query)}


def any_searchable(session: Session, user_id: uuid.UUID) -> bool:
    query = select(DocumentChunk.id).where(
        DocumentChunk.user_id == user_id, DocumentChunk.embedding_model == MODEL_NAME
    )
    return session.scalars(query.limit(1)).first() is not None


def nearest(
    session: Session,
    user_id: uuid.UUID,
    question_vector: Vectors,
    *,
    document_ids: Sequence[uuid.UUID] | None,
    limit: int,
) -> list[uuid.UUID]:
    """The chunks whose meaning is closest to the question, best first."""
    distance = DocumentChunk.embedding.cosine_distance(question_vector)
    query = (
        select(DocumentChunk.id)
        .where(*_searchable(user_id, document_ids))
        # The ID breaks ties, so the same question always gives the same order.
        .order_by(distance, DocumentChunk.id)
        .limit(limit)
    )
    return list(session.scalars(query))


def count_words(
    session: Session,
    user_id: uuid.UUID,
    words: Collection[str],
    *,
    document_ids: Sequence[uuid.UUID] | None,
) -> list[WordMatch]:
    """Every chunk that contains one of these words, and how often."""
    # Splitting every chunk into one row per word and counting those was about 1.6 times slower
    # (scripts/benchmark_keyword_search.py).
    word = func.unnest(cast(list(words), ARRAY(Text))).column_valued("word")
    times = func.cardinality(func.array_positions(DocumentChunk.words, word))
    query = select(DocumentChunk.id, DocumentChunk.token_count, word, times).where(
        *_searchable(user_id, document_ids), word == any_(DocumentChunk.words)
    )
    return [WordMatch(*row) for row in session.execute(query)]


def count_and_average_length(
    session: Session, user_id: uuid.UUID, *, document_ids: Sequence[uuid.UUID] | None
) -> tuple[int, float]:
    query = select(func.count(), func.avg(DocumentChunk.token_count)).where(
        *_searchable(user_id, document_ids)
    )
    count, average = session.execute(query).one()
    return count, float(average or 0)


def load_hits(
    session: Session, user_id: uuid.UUID, question_vector: Vectors, chunk_ids: Sequence[uuid.UUID]
) -> list[SearchHit]:
    """The chunks with these IDs, in this order."""
    query = (
        select(
            DocumentChunk.id,
            DocumentChunk.document_id,
            Document.display_name,
            DocumentChunk.page_number,
            DocumentChunk.content,
            1 - DocumentChunk.embedding.cosine_distance(question_vector),
            DocumentChunk.chunk_index,
        )
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(DocumentChunk.user_id == user_id, DocumentChunk.id.in_(chunk_ids))
    )
    hits = {row[0]: SearchHit(*row[1:]) for row in session.execute(query)}
    # A document can be deleted between the searches and this query.
    return [hits[chunk_id] for chunk_id in chunk_ids if chunk_id in hits]


def _searchable(
    user_id: uuid.UUID, document_ids: Sequence[uuid.UUID] | None
) -> list[ColumnElement[bool]]:
    """Which chunks a search may look at. Every search must use this."""
    conditions = [DocumentChunk.user_id == user_id, DocumentChunk.embedding_model == MODEL_NAME]
    if document_ids is not None:
        conditions.append(DocumentChunk.document_id.in_(document_ids))
    return conditions
