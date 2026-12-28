"""Ask questions about your documents, and manage your chats."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import CurrentUser, SessionDep
from app.core.rate_limit import RateLimit, enforce
from app.models import Conversation
from app.providers.llm import LanguageModel, get_llm
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationResponse,
    MessageResponse,
    RenameConversationRequest,
)
from app.services import chat

router = APIRouter(tags=["chat"])

# Every question costs money, so there is also a limit per day.
CHAT_PER_MINUTE = RateLimit("chat-minute", limit=10, window_seconds=60)
CHAT_PER_DAY = RateLimit("chat-day", limit=200, window_seconds=24 * 60 * 60)


@router.post("/chat", summary="Ask a question about your documents")
def ask(
    body: ChatRequest,
    user: CurrentUser,
    session: SessionDep,
    llm: Annotated[LanguageModel, Depends(get_llm)],
) -> ChatResponse:
    """Answers only from your documents, and shows the page for every statement.

    `answer_status`: `answered`, `partial` (the documents answer only some parts), `conflict`
    (the documents disagree) or `not_found`. In a chat you can ask follow-up questions.
    "Supported by your documents" does not mean that a document is right."""
    enforce(CHAT_PER_MINUTE, str(user.id))
    enforce(CHAT_PER_DAY, str(user.id))
    exchange = chat.ask(
        session,
        llm,
        user.id,
        body.question,
        conversation_id=body.conversation_id,
        document_ids=body.document_ids,
    )
    return ChatResponse.model_validate(exchange)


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
