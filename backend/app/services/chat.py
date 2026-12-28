"""Answers a question from the student's documents and remembers the conversation."""

import textwrap
import time
import uuid
from collections.abc import Sequence
from typing import NamedTuple

import structlog
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.names import is_hidden
from app.models import Conversation, Message
from app.providers.llm import LanguageModel, LlmUnavailable
from app.repositories import conversations
from app.services import search
from app.services.answering import Answer, write_answer

logger = structlog.get_logger()

MAX_TITLE_LENGTH = 100
# Keeps one chat small enough to load at once. Each question adds two messages.
MAX_MESSAGES = 200


class Exchange(NamedTuple):
    conversation: Conversation
    question: Message
    answer: Message


def ask(
    session: Session,
    llm: LanguageModel,
    user_id: uuid.UUID,
    question: str,
    *,
    conversation_id: uuid.UUID | None,
    document_ids: Sequence[uuid.UUID] | None,
) -> Exchange:
    """Search, write the answer, then save both messages together.

    If anything fails, nothing is saved, so a chat never contains a question without an answer.
    """
    if conversation_id is not None:
        get(session, user_id, conversation_id)
        _check_space(session, user_id, conversation_id)

    started = time.monotonic()
    passages = search.search(
        session,
        user_id,
        question,
        document_ids=document_ids,
        limit=get_settings().answer_passages,
    )
    if not passages:
        # Every processed document has text, so this means that there are none. Saying "answer
        # not found" would suggest that we looked somewhere.
        raise AppError(
            "NO_DOCUMENTS", "Upload a document first, and wait until it is processed.", 409
        )
    # Writing takes seconds. Give the database connection back, or a few waiting students
    # would use up all of them.
    session.commit()
    searched = time.monotonic()
    try:
        answer = write_answer(llm, question, passages)
    except LlmUnavailable as exc:
        # Not "answer not found": we could not check, and that is a different fact.
        raise AppError(
            "ANSWER_UNAVAILABLE",
            "The answer could not be written right now. Please try again in a minute.",
            503,
        ) from exc
    timings = {
        "search": round((searched - started) * 1000),
        "write": round((time.monotonic() - searched) * 1000),
    }
    logger.info(
        "question_answered",
        status=answer.status,
        model=answer.model,
        input_tokens=answer.input_tokens,
        output_tokens=answer.output_tokens,
        passages=len(passages),
        search_ms=timings["search"],
        write_ms=timings["write"],
    )
    return _save(session, user_id, conversation_id, question, answer, timings)


def _save(
    session: Session,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID | None,
    question: str,
    answer: Answer,
    timings: dict[str, int],
) -> Exchange:
    if conversation_id is None:
        conversation = Conversation(user_id=user_id, title=_make_title(question))
        session.add(conversation)
        session.flush()
        position = 0
    else:
        # Locked, so two questions at the same moment get different positions. The chat can
        # also have been deleted while the answer was written.
        conversation = get(session, user_id, conversation_id, lock=True)
        position = _check_space(session, user_id, conversation_id)
        conversation.updated_at = func.now()
    asked = Message(
        conversation_id=conversation.id, position=position + 1, role="user", content=question
    )
    answered = Message(
        conversation_id=conversation.id,
        position=position + 2,
        role="assistant",
        content=answer.text,
        answer_status=answer.status,
        model=answer.model,
        input_tokens=answer.input_tokens,
        output_tokens=answer.output_tokens,
        timings_ms=timings,
    )
    session.add_all([asked, answered])
    session.commit()
    for row in (conversation, asked, answered):
        session.refresh(row)  # Reads the times and IDs that the database filled in.
    return Exchange(conversation, asked, answered)


def _check_space(session: Session, user_id: uuid.UUID, conversation_id: uuid.UUID) -> int:
    """Return how many messages there are, or refuse if there is no room for two more."""
    count = conversations.count_messages(session, user_id, conversation_id)
    if count + 2 > MAX_MESSAGES:
        raise AppError("CONVERSATION_FULL", "This chat is full. Please start a new one.", 409)
    return count


def _make_title(question: str) -> str:
    # Spaces instead of nothing, so that words on two lines do not grow together.
    visible = "".join(" " if is_hidden(character) else character for character in question)
    title = textwrap.shorten(visible, MAX_TITLE_LENGTH, placeholder="…")
    # shorten() cuts only between words, so one very long word would leave just "…".
    return title if len(title) > 1 else visible.strip()[:MAX_TITLE_LENGTH] or "New chat"


def get(
    session: Session, user_id: uuid.UUID, conversation_id: uuid.UUID, *, lock: bool = False
) -> Conversation:
    conversation = conversations.get(session, user_id, conversation_id, lock=lock)
    if conversation is None:
        raise AppError("CONVERSATION_NOT_FOUND", "This chat does not exist.", 404)
    return conversation


def list_page(
    session: Session, user_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[Sequence[Conversation], int]:
    return conversations.list_page(session, user_id, limit=limit, offset=offset)


def list_messages(
    session: Session, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> Sequence[Message]:
    return conversations.list_messages(session, user_id, conversation_id)


def rename(
    session: Session, user_id: uuid.UUID, conversation_id: uuid.UUID, title: str
) -> Conversation:
    conversation = get(session, user_id, conversation_id)
    conversation.title = title
    session.commit()
    return conversation


def delete(session: Session, user_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
    """The database deletes the messages together with the chat."""
    session.delete(get(session, user_id, conversation_id, lock=True))
    session.commit()
