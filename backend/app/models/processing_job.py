import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAt, UuidPk


class ProcessingJob(Base):
    """One request to process a document.

    This table is the truth about what must be done. The Redis queue only makes it start
    quickly: if a message is lost, the job is still here and is queued again.
    """

    __tablename__ = "processing_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')", name="status_valid"
        ),
        CheckConstraint("(status = 'failed') = (error_code IS NOT NULL)", name="error_if_failed"),
        # At most one unfinished job per document.
        Index(
            "uq_processing_jobs_active_document",
            "document_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'processing')"),
        ),
        # For finding overdue jobs. It holds only unfinished ones, so it stays tiny.
        Index(
            "ix_processing_jobs_active_next_check_at",
            "next_check_at",
            postgresql_where=text("status IN ('pending', 'processing')"),
        ),
        Index(None, "document_id"),
    )

    id: Mapped[UuidPk]
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(server_default="pending")
    # How often a worker started this job.
    attempts: Mapped[int] = mapped_column(server_default="0")
    error_code: Mapped[str | None]
    # If the job is not finished by then, something was lost and we queue it again.
    next_check_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    created_at: Mapped[CreatedAt]
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
