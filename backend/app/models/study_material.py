import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAt, UuidPk
from app.models.document import Document


class StudyMaterial(Base):
    """A summary, quiz or similar, made from documents. Also the job that makes it.

    One material is one job, so it needs no second table like documents and processing_jobs.
    """

    __tablename__ = "study_materials"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('overview', 'chapters', 'notes', 'important_questions', 'short_answer',"
            " 'multiple_choice', 'flashcards', 'comparison')",
            name="kind_valid",
        ),
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')", name="status_valid"
        ),
        CheckConstraint("(status = 'failed') = (error_code IS NOT NULL)", name="error_if_failed"),
        CheckConstraint("(kind = 'comparison') = (topic IS NOT NULL)", name="topic_if_comparison"),
        CheckConstraint(
            "(kind IN ('important_questions', 'short_answer', 'multiple_choice', 'flashcards'))"
            " = (question_count IS NOT NULL)",
            name="count_if_questions",
        ),
        CheckConstraint(
            "(first_page IS NULL) = (last_page IS NULL) AND first_page >= 1"
            " AND last_page >= first_page",
            name="pages_valid",
        ),
        CheckConstraint("steps_done BETWEEN 0 AND steps_total", name="steps_valid"),
        # Only so that the links to the documents can point to both columns together.
        UniqueConstraint("id", "user_id"),
        Index(None, "user_id", "created_at"),
        # For finding overdue jobs. It holds only unfinished ones, so it stays tiny.
        Index(
            "ix_study_materials_active_next_check_at",
            "next_check_at",
            postgresql_where=text("status IN ('pending', 'processing')"),
        ),
    )

    id: Mapped[UuidPk]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str]
    # What the student asked for.
    topic: Mapped[str | None]
    first_page: Mapped[int | None]
    last_page: Mapped[int | None]
    question_count: Mapped[int | None]

    status: Mapped[str] = mapped_column(server_default="pending")
    error_code: Mapped[str | None]
    # Which parts are read: see study_plan.py. Fixed at the start, so that a second attempt
    # continues exactly where the first one stopped.
    plan: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    steps_done: Mapped[int] = mapped_column(server_default="0")
    steps_total: Mapped[int] = mapped_column(server_default="1")
    # Goes up with every start. Only the newest start may save its results.
    attempts: Mapped[int] = mapped_column(server_default="0")
    # Starts since the last step that worked.
    failures: Mapped[int] = mapped_column(server_default="0")
    next_check_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # For measuring cost.
    model: Mapped[str | None]
    input_tokens: Mapped[int] = mapped_column(server_default="0")
    output_tokens: Mapped[int] = mapped_column(server_default="0")
    created_at: Mapped[CreatedAt]
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    documents: Mapped[list[Document]] = relationship(
        secondary="study_material_documents",
        order_by="StudyMaterialDocument.position",
        viewonly=True,
    )


class StudyMaterialDocument(Base):
    """Which documents a material was made from."""

    __tablename__ = "study_material_documents"
    __table_args__ = (
        # Both columns: the material and its documents always belong to the same student.
        ForeignKeyConstraint(
            ["material_id", "user_id"],
            ["study_materials.id", "study_materials.user_id"],
            ondelete="CASCADE",
        ),
        # No CASCADE: the database refuses to delete a document while text made from it is
        # still here. Checked at the end of the transaction, so the order does not matter.
        ForeignKeyConstraint(
            ["document_id", "user_id"],
            ["documents.id", "documents.user_id"],
            deferrable=True,
            initially="DEFERRED",
        ),
        Index(None, "document_id", "user_id"),
    )

    material_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID]
    position: Mapped[int]


class StudyItem(Base):
    """One fact, question or card."""

    __tablename__ = "study_items"
    __table_args__ = (
        # A step that runs twice cannot leave its items twice.
        UniqueConstraint("material_id", "step", "position"),
    )

    id: Mapped[UuidPk]
    material_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("study_materials.id", ondelete="CASCADE")
    )
    step: Mapped[int]
    position: Mapped[int]
    # Position in plan["sections"].
    section: Mapped[int]
    # See study_content.py. JSON, because every kind looks different, and an item is always
    # read and deleted as a whole.
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
