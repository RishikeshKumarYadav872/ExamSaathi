"""Database queries for conversations and their messages. Every function needs a user_id."""

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Conversation, Message


def get(
    session: Session, user_id: uuid.UUID, conversation_id: uuid.UUID, *, lock: bool = False
) -> Conversation | None:
    query = select(Conversation).where(
        Conversation.id == conversation_id, Conversation.user_id == user_id
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return session.scalars(query).one_or_none()


def list_page(
    session: Session, user_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[Sequence[Conversation], int]:
    mine = Conversation.user_id == user_id
    # The ID breaks ties, so no conversation appears on two pages.
    query = (
        select(Conversation)
        .where(mine)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
    )
    total = session.scalar(select(func.count()).select_from(Conversation).where(mine))
    return session.scalars(query.limit(limit).offset(offset)).all(), total or 0


def list_messages(
    session: Session, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> Sequence[Message]:
    query = (
        select(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(Conversation.user_id == user_id, Conversation.id == conversation_id)
        .order_by(Message.position)
        .options(selectinload(Message.citations))  # One extra query, not one for each message.
    )
    return session.scalars(query).all()


def last_messages(
    session: Session, user_id: uuid.UUID, conversation_id: uuid.UUID, *, limit: int
) -> Sequence[Message]:
    """The end of the chat, oldest first."""
    query = (
        select(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(Conversation.user_id == user_id, Conversation.id == conversation_id)
        .order_by(Message.position.desc())
        .limit(limit)
    )
    return session.scalars(query).all()[::-1]


def count_messages(session: Session, user_id: uuid.UUID, conversation_id: uuid.UUID) -> int:
    query = (
        select(func.count())
        .select_from(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(Conversation.user_id == user_id, Conversation.id == conversation_id)
    )
    return session.scalar(query) or 0
