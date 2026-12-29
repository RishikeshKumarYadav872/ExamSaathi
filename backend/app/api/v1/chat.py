"""Ask questions about your documents, and manage your chats."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.api.deps import CurrentUser, SessionDep
from app.core.errors import AppError
from app.core.rate_limit import RateLimit, enforce
from app.models import Conversation
from app.providers.llm import LanguageModel, get_llm
from app.providers.web_search import WebSearchProvider, get_web_search
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationResponse,
    MessageResponse,
    RenameConversationRequest,
    WebSearchRequest,
)
from app.services import chat, web_answers
from app.services.web_answers import STATUSES_FOR_WEB

router = APIRouter(tags=["chat"])

# Every question costs money, so there is also a limit per day.
CHAT_PER_MINUTE = RateLimit("chat-minute", limit=10, window_seconds=60)
CHAT_PER_DAY = RateLimit("chat-day", limit=200, window_seconds=24 * 60 * 60)
# All students share the free searches of a month (1,000 at Tavily).
WEB_PER_MINUTE = RateLimit("web-minute", limit=5, window_seconds=60)
WEB_PER_DAY = RateLimit("web-day", limit=20, window_seconds=24 * 60 * 60)

WebSearch = Annotated[WebSearchProvider | None, Depends(get_web_search)]


@router.post("/chat", summary="Ask a question about your documents")
def ask(
    body: ChatRequest,
    user: CurrentUser,
    session: SessionDep,
    llm: Annotated[LanguageModel, Depends(get_llm)],
    web: WebSearch,
) -> ChatResponse:
    """Answers only from your documents, and shows the page for every statement.

    `answer_status`: `answered`, `partial` (the documents answer only some parts), `conflict`
    (the documents disagree) or `not_found`. In a chat you can ask follow-up questions.
    "Supported by your documents" does not mean that a document is right.

    This never searches the web. In the mode `document_web`, `web_search` tells you whether the
    student can allow a search as the next step."""
    if body.mode == "document_web":
        _require(web)  # Do not offer something that cannot work.
    enforce(CHAT_PER_MINUTE, str(user.id))
    enforce(CHAT_PER_DAY, str(user.id))
    exchange = chat.ask(
        session,
        llm,
        user.id,
        body.question,
        conversation_id=body.conversation_id,
        document_ids=body.document_ids,
        mode=body.mode,
    )
    next_step: Literal["no", "ask", "allowed"] = "no"
    if body.mode == "document_web" and exchange.answer.answer_status in STATUSES_FOR_WEB:
        next_step = "allowed" if user.allow_web_search else "ask"
    return ChatResponse(
        conversation=ConversationResponse.model_validate(exchange.conversation),
        question=MessageResponse.model_validate(exchange.question),
        answer=MessageResponse.model_validate(exchange.answer),
        web_search=next_step,
    )


@router.post(
    "/chat/{answer_id}/web-search",
    summary="Allow a web search for a question",
)
def search_web(
    answer_id: uuid.UUID,
    body: WebSearchRequest,
    user: CurrentUser,
    session: SessionDep,
    llm: Annotated[LanguageModel, Depends(get_llm)],
    web: WebSearch,
) -> MessageResponse:
    """Only for a question in the mode `document_web` that your documents did not fully answer,
    and only with your permission.

    The result is a separate message with links. The search service gets your question, never
    text from your documents."""
    enforce(WEB_PER_MINUTE, str(user.id))
    enforce(WEB_PER_DAY, str(user.id))
    answer = web_answers.answer_from_web(
        session, llm, _require(web), user, answer_id, permission=body.permission
    )
    return MessageResponse.model_validate(answer)


def _require(web: WebSearchProvider | None) -> WebSearchProvider:
    if web is None:
        raise AppError(
            "WEB_SEARCH_NOT_CONFIGURED",
            "Web search is not set up on this server. Please use the Document Only mode.",
            503,
        )
    return web


@router.get("/conversations", summary="List your chats, latest first")
def list_conversations(
    user: CurrentUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> ConversationListResponse:
    items, total = chat.list_page(session, user.id, limit=limit, offset=offset)
    return ConversationListResponse(
        items=[ConversationResponse.model_validate(item) for item in items], total=total
    )


@router.get("/conversations/{conversation_id}", summary="Open a chat with all its messages")
def get_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ConversationDetailResponse:
    conversation = chat.get(session, user.id, conversation_id)
    messages = chat.list_messages(session, user.id, conversation_id)
    return ConversationDetailResponse(
        **ConversationResponse.model_validate(conversation).model_dump(),
        messages=[MessageResponse.model_validate(message) for message in messages],
    )


@router.patch(
    "/conversations/{conversation_id}",
    response_model=ConversationResponse,
    summary="Rename a chat",
)
def rename_conversation(
    conversation_id: uuid.UUID,
    body: RenameConversationRequest,
    user: CurrentUser,
    session: SessionDep,
) -> Conversation:
    return chat.rename(session, user.id, conversation_id, body.title)


@router.delete("/conversations/{conversation_id}", status_code=204, summary="Delete a chat")
def delete_conversation(conversation_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    chat.delete(session, user.id, conversation_id)
