import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UuidPk


class MessageCitation(Base):
    """One place in a document that supports an answer. "[2]" in the answer is position 2."""

    __tablename__ = "message_citations"
    __table_args__ = (
        UniqueConstraint("message_id", "position"),
        CheckConstraint("position > 0", name="position_positive"),
        CheckConstraint("page_number > 0", name="page_number_positive"),
        # Deleting a document has to find its citations.
        Index(None, "document_id"),
    )

    id: Mapped[UuidPk]
    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"))
    position: Mapped[int]
    # Empty after the document was deleted. The name and page stay, so that an old answer
    # still says where it came from.
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )
    document_name: Mapped[str]
    page_number: Mapped[int]
    # Copied from our own text of the document, never from what the language model wrote.
    # Erased together with the document.
    excerpt: Mapped[str | None]
