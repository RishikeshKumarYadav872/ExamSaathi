import uuid
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAt, UuidPk


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        # Per user, not global. A global rule would tell a student that someone else
        # already has the same file.
        UniqueConstraint("user_id", "sha256"),
        # Only so that chunks can point to both columns together.
        UniqueConstraint("id", "user_id"),
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')", name="status_valid"
        ),
        CheckConstraint("(status = 'failed') = (error_code IS NOT NULL)", name="error_if_failed"),
        CheckConstraint("size_bytes > 0", name="size_positive"),
        CheckConstraint("page_count > 0", name="page_count_positive"),
        # For "my documents, newest first". PostgreSQL can read an index backwards.
        Index(None, "user_id", "created_at"),
    )

    id: Mapped[UuidPk]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    display_name: Mapped[str]
    # Where the file is stored. We create it; it never contains the student's file name.
    storage_key: Mapped[str] = mapped_column(unique=True)
    sha256: Mapped[str]
    size_bytes: Mapped[int]
    mime_type: Mapped[str]
    page_count: Mapped[int]
    status: Mapped[str] = mapped_column(server_default="pending")
    error_code: Mapped[str | None]
    # Known after processing. Fewer than page_count means that some pages are only pictures.
    pages_with_text: Mapped[int | None]
    # A list of {"title", "first_page"}, always read as a whole. Empty if we found none, NULL if
    # the document was processed before we looked for chapters.
    chapters: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    created_at: Mapped[CreatedAt]
