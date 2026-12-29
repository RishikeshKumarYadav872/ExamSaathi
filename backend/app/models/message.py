import uuid

from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAt, UuidPk
from app.models.message_citation import MessageCitation


class Message(Base):
    """A question from the student ("user") or an answer from us ("assistant")."""

    __tablename__ = "messages"
    __table_args__ = (
        # The order inside a chat. A question and its answer are saved at the same moment,
        # so created_at cannot tell which came first.
        UniqueConstraint("conversation_id", "position"),
        CheckConstraint("role IN ('user', 'assistant')", name="role_valid"),
        CheckConstraint(
            "answer_status IN ('answered', 'partial', 'conflict', 'not_found')",
            name="answer_status_valid",
        ),
        CheckConstraint(
            "(role = 'assistant') = (answer_status IS NOT NULL)", name="status_if_answer"
        ),
        CheckConstraint("role = 'user' OR understood_as IS NULL", name="understood_if_question"),
        CheckConstraint("position > 0", name="position_positive"),
        CheckConstraint("mode IN ('document_only', 'document_web')", name="mode_valid"),
        CheckConstraint("(role = 'user') = (mode IS NOT NULL)", name="mode_if_question"),
        CheckConstraint("source_type IN ('documents', 'web')", name="source_type_valid"),
        CheckConstraint(
            "(role = 'assistant') = (source_type IS NOT NULL)", name="source_type_if_answer"
        ),
        CheckConstraint(
            "(source_type IS NOT DISTINCT FROM 'web') = (web_answer_to IS NOT NULL)"
            " AND (source_type IS NOT DISTINCT FROM 'web') = (web_query IS NOT NULL)",
            name="web_fields_if_web",
        ),
        # Lets the citations point to both, so they always have the type of their answer.
        UniqueConstraint("id", "source_type"),
        # One web answer for each question, even if a student clicks twice.
        UniqueConstraint("web_answer_to"),
    )

    id: Mapped[UuidPk]
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    position: Mapped[int]
    role: Mapped[str]
    content: Mapped[str]
    # Only for follow-up questions: "and its disadvantages?" as a full question.
    understood_as: Mapped[str | None]
    # Only for questions: whether the student allowed web answers at all.
    mode: Mapped[str | None]
    answer_status: Mapped[str | None]
    # Only for answers: "documents" or "web", never both.
    source_type: Mapped[str | None]
    # Only for web answers: the answer from the documents that was not enough, and exactly what
    # we sent to the search service.
    web_answer_to: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE")
    )
    web_query: Mapped[str | None]
    # The rest is for measuring cost and speed. Only answers have it.
    model: Mapped[str | None]
    input_tokens: Mapped[int | None]
    # Includes the model's "thinking", because it is paid for in the same way.
    output_tokens: Mapped[int | None]
    timings_ms: Mapped[dict[str, int] | None] = mapped_column(JSONB)
    created_at: Mapped[CreatedAt]

    citations: Mapped[list[MessageCitation]] = relationship(
        order_by=MessageCitation.position, passive_deletes=True
    )
