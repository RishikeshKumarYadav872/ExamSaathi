import uuid

from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAt, UuidPk


class Message(Base):
    """A question from the student ("user") or an answer from us ("assistant")."""

    __tablename__ = "messages"
    __table_args__ = (
        # The order inside a chat. A question and its answer are saved at the same moment,
        # so created_at cannot tell which came first.
        UniqueConstraint("conversation_id", "position"),
        CheckConstraint("role IN ('user', 'assistant')", name="role_valid"),
        CheckConstraint("answer_status IN ('answered', 'not_found')", name="answer_status_valid"),
        CheckConstraint(
            "(role = 'assistant') = (answer_status IS NOT NULL)", name="status_if_answer"
        ),
        CheckConstraint("position > 0", name="position_positive"),
    )

    id: Mapped[UuidPk]
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    position: Mapped[int]
    role: Mapped[str]
    content: Mapped[str]
    answer_status: Mapped[str | None]
    # The rest is for measuring cost and speed. Only answers have it.
    model: Mapped[str | None]
    input_tokens: Mapped[int | None]
    # Includes the model's "thinking", because it is paid for in the same way.
    output_tokens: Mapped[int | None]
    timings_ms: Mapped[dict[str, int] | None] = mapped_column(JSONB)
    created_at: Mapped[CreatedAt]
