import uuid

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UuidPk


class MessageCitation(Base):
    """One place, in a document or on the web, that supports an answer. "[2]" is position 2."""

    __tablename__ = "message_citations"
    __table_args__ = (
        # Both columns: a web answer can never have a citation from a document, or the reverse.
        ForeignKeyConstraint(
            ["message_id", "source_type"],
            ["messages.id", "messages.source_type"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("message_id", "position"),
        CheckConstraint(
            "source_type = 'documents' AND document_name IS NOT NULL AND page_number IS NOT NULL"
            " AND url IS NULL AND title IS NULL"
            " OR source_type = 'web' AND url IS NOT NULL AND title IS NOT NULL"
            " AND excerpt IS NOT NULL AND document_id IS NULL AND document_name IS NULL"
            " AND page_number IS NULL",
            name="one_kind_of_source",
        ),
        CheckConstraint("position > 0", name="position_positive"),
        CheckConstraint("page_number > 0", name="page_number_positive"),
        # Deleting a document has to find its citations.
        Index(None, "document_id"),
    )

    id: Mapped[UuidPk]
    message_id: Mapped[uuid.UUID]
    source_type: Mapped[str]
    position: Mapped[int]
    # Empty after the document was deleted. The name and page stay, so that an old answer
    # still says where it came from.
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )
    document_name: Mapped[str | None]
    page_number: Mapped[int | None]
    url: Mapped[str | None]
    title: Mapped[str | None]
    # Copied from the document or web page itself, never from what the language model wrote.
    # Erased together with the document.
    excerpt: Mapped[str | None]
