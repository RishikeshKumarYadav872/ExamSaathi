"""Answers a question from the web, after the documents were not enough.

This is the only place that searches the web. It needs three things: the question was asked in
the web mode, the documents did not fully answer it, and the student gave permission.

It reads no text from the documents. The search service and the language model get only the
student's own questions, so nothing from a private PDF can leave through a web search.
"""

import time
import uuid
from collections.abc import Sequence

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.models import Message, MessageCitation, User
from app.providers.llm import LanguageModel, LlmUnavailable
from app.providers.web_search import WebSearchProvider, WebSearchUnavailable
from app.repositories import conversations
from app.services import chat
from app.services.answering import Answer, write_answer
from app.services.model_calls import Usage
from app.services.sources import WEB, WebCitation
from app.services.steps import Step, Steps
from app.services.understanding import ChatLine, understand
from app.services.web_pages import to_passages

EARLIER_QUESTIONS = 3
# With "answered" the documents are enough, and with "conflict" they do say something.
STATUSES_FOR_WEB = frozenset({"not_found", "partial"})


def answer_from_web(
    session: Session,
    llm: LanguageModel,
    web: WebSearchProvider,
    user: User,
    answer_id: uuid.UUID,
    *,
    permission: bool,
) -> Steps[Message]:
    """Search the web for the question behind this answer, and save the result as a separate
    message. Asking twice returns the same answer. All checks happen before the first step."""
    found = conversations.get_answer(session, user.id, answer_id)
    if found is None:
        raise AppError("ANSWER_NOT_FOUND", "This answer does not exist.", 404)
    question, document_answer = found
    if question.mode != "document_web":
        raise AppError("WEB_SEARCH_OFF", "This question was asked in Document Only mode.", 403)
    if document_answer.answer_status not in STATUSES_FOR_WEB:
        raise AppError("WEB_SEARCH_NOT_NEEDED", "Your documents answer this question.", 409)
    if not (permission or user.allow_web_search):
        raise AppError("WEB_PERMISSION_REQUIRED", "Please allow the web search first.", 403)
    existing = conversations.get_web_answer(session, user.id, answer_id)
    if existing is not None:
        return existing

    user_id, conversation_id = user.id, question.conversation_id
    chat.check_space(session, user_id, conversation_id, needed=1)
    asked = question.content
    earlier = conversations.questions_before(session, user_id, question, limit=EARLIER_QUESTIONS)
    session.commit()  # Gives the database connection back while we wait for others.

    usage = Usage(deadline=time.monotonic() + get_settings().answer_timeout_seconds)
    try:
        query, answer, timings = yield from _search_and_write(llm, web, usage, asked, earlier)
        yield Step("saving")  # The last moment to stop.
    except LlmUnavailable as exc:
        raise chat.answer_unavailable(usage, exc) from exc
    except WebSearchUnavailable as exc:
        # Not "no answer found": we could not look.
        raise AppError(
            "WEB_SEARCH_UNAVAILABLE",
            "The web search did not work, so there is no web answer. Please try again later.",
            503,
        ) from exc
    except GeneratorExit:
        chat.log_stopped(usage)
        raise
    chat.log_answer("web", answer, usage, timings)

    conversation = chat.get(session, user_id, conversation_id, lock=True)
    # A second click at the same moment may have been faster.
    existing = conversations.get_web_answer(session, user_id, answer_id)
    if existing is not None:
        session.commit()
        return existing
    position = chat.check_space(session, user_id, conversation_id, needed=1)
    conversation.updated_at = func.now()
    message = Message(
        conversation_id=conversation_id,
        position=position + 1,
        source_type="web",
        web_answer_to=answer_id,
        web_query=query,
        citations=[
            MessageCitation(position=n, url=c.url, title=c.title, excerpt=c.excerpt)
            for n, c in enumerate(answer.citations, start=1)
        ],
        **chat.answer_fields(answer, usage, timings),
    )
    session.add(message)
    session.commit()
    session.refresh(message)
    session.commit()  # Gives the connection back.
    return message


def _search_and_write(
    llm: LanguageModel,
    web: WebSearchProvider,
    usage: Usage,
    asked: str,
    earlier: Sequence[str],
) -> Steps[tuple[str, Answer[WebCitation], dict[str, int]]]:
    yield Step("understanding")
    started = time.monotonic()
    # The documents' own version of a follow-up question can contain words from an answer, and
    # so from a PDF. Here the question is completed again, from the student's questions alone.
    understood = understand(llm, usage, asked, [ChatLine("user", text) for text in earlier])
    ready = time.monotonic()
    yield Step("searching")
    pages = web.search(understood.question)
    searched = time.monotonic()
    passages = to_passages(pages)
    if passages:
        yield Step("writing", tuple(dict.fromkeys(p.site for p in passages)))
        answer = yield from write_answer(llm, usage, understood, passages, WEB)
    else:
        answer = Answer("not_found", WEB.not_found)
    timings = {
        "understand": round((ready - started) * 1000),
        "web_search": round((searched - ready) * 1000),
        **answer.timings_ms,
    }
    return understood.question, answer, timings
