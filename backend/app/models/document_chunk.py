import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAt, UuidPk
from app.providers.embeddings import DIMENSIONS, Vectors


class DocumentChunk(Base):
    """A small piece of one page. Search and citations work with chunks."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        # Both columns together, so a chunk can never have a different owner than its document.
        ForeignKeyConstraint(
            ["document_id", "user_id"], ["documents.id", "documents.user_id"], ondelete="CASCADE"
        ),
        # A job that runs twice cannot leave the same chunk twice.
        UniqueConstraint("document_id", "chunk_index"),
        CheckConstraint("page_number >= 1", name="page_number_positive"),
        CheckConstraint("chunk_index >= 0", name="chunk_index_not_negative"),
        # The embedding model silently ignores everything after 512 tokens.
        CheckConstraint("token_count BETWEEN 1 AND 510", name="token_count_fits_model"),
        # Every search looks only at one user's chunks.
        Index(None, "user_id", "document_id"),
    )

    id: Mapped[UuidPk]
    document_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]
    page_number: Mapped[int]
    chunk_index: Mapped[int]
    content: Mapped[str]
    token_count: Mapped[int]
    # Deferred: loaded only when asked for, because it is big and rarely needed.
    embedding: Mapped[Vectors] = mapped_column(Vector(DIMENSIONS), deferred=True)
    # Vectors of different models cannot be compared, so searches check this.
    embedding_model: Mapped[str]
    # For keyword search: see app/ingestion/words.py. If its rules change, a migration must
    # fill this column again, or questions and documents no longer match.
    words: Mapped[list[str]] = mapped_column(ARRAY(Text), deferred=True)
    created_at: Mapped[CreatedAt]
