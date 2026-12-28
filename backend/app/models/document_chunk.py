import uuid

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, UniqueConstraint
from sqlalchemy.orm import Mapped

from app.models.base import Base, CreatedAt, UuidPk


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
    created_at: Mapped[CreatedAt]
