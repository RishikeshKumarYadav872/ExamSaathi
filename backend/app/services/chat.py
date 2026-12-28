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
from app.models import Conversation, Message, MessageCitation
from app.providers.llm import LanguageModel, LlmUnavailable
from app.repositories import chunks, conversations, documents
from app.services import search
from app.services.answering import Answer, write_answer
from app.services.model_calls import Usage
from app.services.understanding import ChatLine, Understood, understand

logger = structlog.get_logger()

MAX_TITLE_LENGTH = 100
# Keeps one chat small enough to load at once. Each question adds two messages.
MAX_MESSAGES = 200
# What the model sees of the chat to understand a follow-up question: three questions with
# their answers. Long answers are cut, because their beginning is enough for that.
HISTORY_MESSAGES = 6
HISTORY_CHARACTERS = 1000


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
    """Understand the question, search, write and check the answer, then save both messages.

    If anything fails, nothing is saved, so a chat never contains a question without an answer.
    """
    if conversation_id is not None:
        get(session, user_id, conversation_id)
        _check_space(session, user_id, conversation_id)
    # Before the first call to the model, because every call costs money.
    if document_ids is not None:
        search.check_selection(session, user_id, set(document_ids))
    elif not chunks.any_searchable(session, user_id):
        raise _no_documents()
    history = _history(session, user_id, conversation_id)

    usage = Usage()
    try:
        understood, answer, timings = _answer(
            session, llm, usage, user_id, question, history, document_ids
        )
    except LlmUnavailable as exc:
        logger.error(
            "answer_failed", input_tokens=usage.input_tokens, output_tokens=usage.output_tokens
        )
        # Not "answer not found": we could not check, and that is a different fact.
        raise AppError(
            "ANSWER_UNAVAILABLE",
            "The answer could not be written right now. Please try again in a minute.",
            503,
        ) from exc
    logger.info(
        "question_answered",
        status=answer.status,
        model=usage.model,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        citations=len(answer.citations),
        **{f"{name}_ms": value for name, value in timings.items()},
    )
    return _save(session, user_id, conversation_id, question, understood, answer, usage, timings)


def _answer(
    session: Session,
    llm: LanguageModel,
    usage: Usage,
    user_id: uuid.UUID,
    question: str,
    history: Sequence[ChatLine],
    document_ids: Sequence[uuid.UUID] | None,
) -> tuple[Understood, Answer, dict[str, int]]:
    # The model takes seconds. Give the database connection back before every call, or a few
    # waiting students would use up all of them.
    session.commit()
    started = time.monotonic()
    # From here on, the chat is not used any more. It explains the question, but it is never
    # evidence: an old answer must not prove a new one.
    understood = understand(llm, usage, question, history)
    ready = time.monotonic()
    passages = search.search(
        session,
        user_id,
        understood.question,
        document_ids=document_ids,
        limit=get_settings().answer_passages,
    )
    if not passages:
        raise _no_documents()  # Deleted a moment ago.
    session.commit()
    searched = time.monotonic()
    answer = write_answer(llm, usage, understood, passages)
    timings = {
        "understand": round((ready - started) * 1000),
        "search": round((searched - ready) * 1000),
        **answer.timings_ms,
    }
    return understood, answer, timings


def _history(
    session: Session, user_id: uuid.UUID, conversation_id: uuid.UUID | None
) -> list[ChatLine]:
    if conversation_id is None:
        return []
    messages = conversations.last_messages(
        session, user_id, conversation_id, limit=HISTORY_MESSAGES
    )
    return [
        ChatLine("user", message.understood_as or message.content)
        if message.role == "user"
        else ChatLine("assistant", message.content[:HISTORY_CHARACTERS])
        for message in messages
    ]


def _no_documents() -> AppError:
    # Saying "answer not found" would suggest that we looked somewhere.
    return AppError("NO_DOCUMENTS", "Upload a document first, and wait until it is processed.", 409)


def _save(
    session: Session,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID | None,
    question: str,
    understood: Understood,
    answer: Answer,
    usage: Usage,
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
        conversation_id=conversation.id,
        position=position + 1,
        role="user",
        content=question,
        understood_as=None if understood.question == question else understood.question,
    )
    answered = Message(
        conversation_id=conversation.id,
        position=position + 2,
        role="assistant",
        content=answer.text,
        answer_status=answer.status,
        model=usage.model,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        timings_ms=timings,
        citations=_citations(session, user_id, answer),
    )
    session.add_all([asked, answered])
    session.commit()
    for row in (conversation, asked, answered):
        session.refresh(row)  # Reads the times and IDs that the database filled in.
    return Exchange(conversation, asked, answered)


def _citations(session: Session, user_id: uuid.UUID, answer: Answer) -> list[MessageCitation]:
    # A document can be deleted while the answer is written. Then only its name and page are
    # kept. The lock makes a deletion at this very moment wait for us.
    existing = documents.lock_existing(session, user_id, {c.document_id for c in answer.citations})
    return [
        MessageCitation(
            position=position,
            document_id=citation.document_id if citation.document_id in existing else None,
            document_name=citation.document_name,
            page_number=citation.page_number,
            excerpt=citation.excerpt if citation.document_id in existing else None,
        )
        for position, citation in enumerate(answer.citations, start=1)
    ]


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
