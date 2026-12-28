"""What the API accepts and returns for chat."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.core.names import reject_hidden_characters
from app.schemas.search import DocumentSelection, Question
from app.services.answering import AnswerStatus
from app.services.chat import MAX_TITLE_LENGTH

Title = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TITLE_LENGTH),
    AfterValidator(reject_hidden_characters),
]


class ChatRequest(BaseModel):
    # An unknown field is an error. Someone who asks for a mode that does not exist yet must
    # not think that they got it.
    model_config = ConfigDict(extra="forbid")

    question: Question
    # Leave it out to start a new chat.
    conversation_id: uuid.UUID | None = None
    # Leave it out to use all your documents.
    document_ids: DocumentSelection | None = None
    mode: Literal["document_only"] = "document_only"


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class CitationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    position: int = Field(description="“[2]” at the end of a line in the answer is position 2.")
    document_id: uuid.UUID | None = Field(description="Empty if the document was deleted.")
    document_name: str = Field(description="The name when the answer was written.")
    page_number: int
    excerpt: str | None = Field(
        description="The exact words in the document. Empty if the document was deleted."
    )


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: Literal["user", "assistant"]
    content: str
    understood_as: str | None = Field(
        description="Only for follow-up questions: the full question that we searched for."
    )
    answer_status: AnswerStatus | None = Field(description="Only for answers.")
    citations: list[CitationResponse]
    created_at: datetime


class ChatResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    conversation: ConversationResponse
    question: MessageResponse
    answer: MessageResponse


class ConversationListResponse(BaseModel):
    items: list[ConversationResponse]
    total: int


class ConversationDetailResponse(ConversationResponse):
    messages: list[MessageResponse]


class RenameConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title
