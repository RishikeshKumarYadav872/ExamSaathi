import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAt, UuidPk


class EvaluationRun(Base):
    """One measurement. Like study material, it is also the job that does the work."""

    __tablename__ = "evaluation_runs"
    __table_args__ = (
        CheckConstraint("kind IN ('search', 'answers')", name="kind_valid"),
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')", name="status_valid"
        ),
        CheckConstraint("(status = 'failed') = (error_code IS NOT NULL)", name="error_if_failed"),
        # A search run always compares all methods. An answers run uses one.
        CheckConstraint("(kind = 'answers') = (method IS NOT NULL)", name="method_if_answers"),
        CheckConstraint("steps_done BETWEEN 0 AND steps_total", name="steps_valid"),
        Index(None, "created_at"),
        # For finding overdue jobs. It holds only unfinished ones, so it stays tiny.
        Index(
            "ix_evaluation_runs_active_next_check_at",
            "next_check_at",
            postgresql_where=text("status IN ('pending', 'processing')"),
        ),
    )

    id: Mapped[UuidPk]
    kind: Mapped[str]
    method: Mapped[str | None]
    with_judge: Mapped[bool] = mapped_column(server_default="false")
    # What was measured: models, settings, questions and code.
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB)
    git_commit: Mapped[str]
    # Written after every question. See Summary in app/evaluation/measures.py.
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    status: Mapped[str] = mapped_column(server_default="pending")
    error_code: Mapped[str | None]
    steps_done: Mapped[int] = mapped_column(server_default="0")
    steps_total: Mapped[int]
    # Goes up with every start. Only the newest start may save its results.
    attempts: Mapped[int] = mapped_column(server_default="0")
    # Starts since the last step that worked.
    failures: Mapped[int] = mapped_column(server_default="0")
    next_check_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    created_at: Mapped[CreatedAt]
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EvaluationResult(Base):
    """What was measured for one question."""

    __tablename__ = "evaluation_results"
    __table_args__ = (
        # A question that is measured twice cannot count twice.
        UniqueConstraint("run_id", "question_id"),
    )

    id: Mapped[UuidPk]
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"))
    # From evaluation/questions.json, for example "test-one-1".
    question_id: Mapped[str]
    # SearchScores or AnswerScore from app/evaluation/measures.py.
    scores: Mapped[dict[str, Any]] = mapped_column(JSONB)
