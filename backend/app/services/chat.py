"""Answers a question from the student's documents and remembers the conversation."""

import textwrap
import time
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple

import structlog
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.names import is_hidden
from app.models import Conversation, Message, MessageCitation
from app.providers.llm import LONGEST_WAIT, WAIT_RESERVE, LanguageModel, LlmUnavailable
from app.repositories import chunks, conversations, documents
from app.services import search
from app.services.answering import Answer, write_answer
from app.services.model_calls import Usage
from app.services.sources import DOCUMENTS, DOCUMENTS_BEFORE_WEB, AnswerMode, Citation, SourceType
from app.services.steps import Step, Steps
from app.services.understanding import ChatLine, Understood, understand

logger = structlog.get_logger()

MAX_TITLE_LENGTH = 100
# Keeps one chat small enough to load at once. Each question adds two messages, and sometimes
# a third one with an answer from the web.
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
    mode: AnswerMode,
) -> Steps[Exchange]:
    """Understand the question, search, write and check the answer, then save both messages.

    This never searches the web, in no mode. See web_answers.py.

    If anything fails or the student presses Stop, nothing is saved, so a chat never contains a
    question without an answer. All checks happen before the first step.
    """
    if conversation_id is not None:
        get(session, user_id, conversation_id)
        check_space(session, user_id, conversation_id, needed=2)
    # Before the first call to the model, because every call costs money.
    if document_ids is not None:
        search.check_selection(session, user_id, set(document_ids))
    elif not chunks.any_searchable(session, user_id):
        raise _no_documents()
    history = _history(session, user_id, conversation_id)

    usage = Usage(deadline=time.monotonic() + get_settings().answer_timeout_seconds)
    try:
        understood, answer, timings = yield from _answer(
            session, llm, usage, user_id, question, history, document_ids, mode
        )
        yield Step("saving")  # The last moment to stop.
    except LlmUnavailable as exc:
        raise answer_unavailable(usage, exc) from exc
    except GeneratorExit:
        log_stopped(usage)
        raise
    log_answer("documents", answer, usage, timings)
    return _save(
        session, user_id, conversation_id, question, mode, understood, answer, usage, timings
    )


def _answer(
    session: Session,
    llm: LanguageModel,
    usage: Usage,
    user_id: uuid.UUID,
    question: str,
    history: Sequence[ChatLine],
    document_ids: Sequence[uuid.UUID] | None,
    mode: AnswerMode,
) -> Steps[tuple[Understood, Answer[Citation], dict[str, int]]]:
    # The model takes seconds. Give the database connection back before every call, or a few
    # waiting students would use up all of them.
    session.commit()
    yield Step("understanding")
    started = time.monotonic()
    # From here on, the chat is not used any more. It explains the question, but it is never
    # evidence: an old answer must not prove a new one.
    understood = understand(llm, usage, question, history)
    ready = time.monotonic()
    yield Step("searching")
    passages = search.search_whole_sentences(
        session,
        user_id,
        understood.question,
        document_ids=document_ids,
        limit=get_settings().answer_passages,
    )
    if not passages:
        raise _no_documents()  # Deleted a moment ago.
    searched = time.monotonic()
    # In the order of the search, each name once.
    yield Step("writing", tuple(dict.fromkeys(p.document_name for p in passages)))
    answer = yield from write_answer(
        llm,
        usage,
        understood,
        passages,
        DOCUMENTS if mode == "document_only" else DOCUMENTS_BEFORE_WEB,
    )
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
    # Without the answers from the web. Otherwise a fact from the web could slip into the full
    # version of this question, and from there into an answer from the documents.
    messages = conversations.last_document_messages(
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
    mode: AnswerMode,
    understood: Understood,
    answer: Answer[Citation],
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
        position = check_space(session, user_id, conversation_id, needed=2)
        conversation.updated_at = func.now()
    asked = Message(
        conversation_id=conversation.id,
        position=position + 1,
        role="user",
        content=question,
        mode=mode,
        understood_as=None if understood.question == question else understood.question,
    )
    answered = Message(
        conversation_id=conversation.id,
        position=position + 2,
        source_type="documents",
        **answer_fields(answer, usage, timings),
        citations=_citations(session, user_id, answer),
    )
    session.add_all([asked, answered])
    session.commit()
    for row in (conversation, asked, answered):
        session.refresh(row)  # Reads the times and IDs that the database filled in.
    session.commit()  # Gives the connection back.
    return Exchange(conversation, asked, answered)


def _citations(
    session: Session, user_id: uuid.UUID, answer: Answer[Citation]
) -> list[MessageCitation]:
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


def answer_fields(answer: Answer[Any], usage: Usage, timings: dict[str, int]) -> dict[str, Any]:
    """The columns that answers from documents and from the web fill in the same way."""
    return {
        "role": "assistant",
        "content": answer.text,
        "answer_status": answer.status,
        "model": usage.model,
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "timings_ms": timings,
    }


def log_answer(
    source_type: SourceType, answer: Answer[Any], usage: Usage, timings: dict[str, int]
) -> None:
    """Only numbers, never any text."""
    logger.info(
        "question_answered",
        source_type=source_type,
        status=answer.status,
        model=usage.model,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        citations=len(answer.citations),
        **{f"{name}_ms": value for name, value in timings.items()},
    )


def log_stopped(usage: Usage) -> None:
    """The student pressed Stop or closed the page. The calls until then still cost money."""
    logger.info(
        "answer_stopped", input_tokens=usage.input_tokens, output_tokens=usage.output_tokens
    )


def answer_unavailable(usage: Usage, reason: LlmUnavailable) -> AppError:
    logger.error(
        "answer_failed", input_tokens=usage.input_tokens, output_tokens=usage.output_tokens
    )
    details = None
    # Not "answer not found": we could not check, and that is a different fact.
    if reason.limit_reached:
        message = "The language model has reached its limit for now. Please try again later."
        if reason.wait_seconds:
            # The page shows it in the student's own time zone.
            wait = min(timedelta(seconds=reason.wait_seconds) + WAIT_RESERVE, LONGEST_WAIT)
            details = {"retry_at": (datetime.now(UTC) + wait).isoformat()}
    else:
        message = "The answer could not be written right now. Please try again in a minute."
    return AppError("ANSWER_UNAVAILABLE", message, 503, details=details)


def check_space(
    session: Session, user_id: uuid.UUID, conversation_id: uuid.UUID, *, needed: int
) -> int:
    """Return how many messages there are, or refuse if there is no room for the new ones."""
    count = conversations.count_messages(session, user_id, conversation_id)
    if count + needed > MAX_MESSAGES:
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
