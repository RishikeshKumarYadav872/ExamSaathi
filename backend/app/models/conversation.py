import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAt, UuidPk


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        # For "my chats, latest first".
        Index(None, "user_id", "updated_at"),
    )

    id: Mapped[UuidPk]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str]
    created_at: Mapped[CreatedAt]
    # When the last message was added.
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
