"""What the API accepts and returns for chat."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.core.names import reject_hidden_characters
from app.schemas.search import DocumentSelection, Question
from app.services.answering import AnswerStatus
from app.services.chat import MAX_TITLE_LENGTH
from app.services.sources import AnswerMode, SourceType

Title = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TITLE_LENGTH),
    AfterValidator(reject_hidden_characters),
]


class ChatRequest(BaseModel):
    # An unknown field is an error, so nobody can believe that it had an effect.
    model_config = ConfigDict(extra="forbid")

    question: Question
    # Leave it out to start a new chat.
    conversation_id: uuid.UUID | None = None
    # Leave it out to use all your documents.
    document_ids: DocumentSelection | None = None
    mode: AnswerMode = Field(
        default="document_only",
        description="`document_web`: you can allow a web search if your documents are not enough.",
    )


class WebSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Strict: only true is a permission, not "yes" or 1.
    permission: bool = Field(
        default=False,
        strict=True,
        description="The student allows this one search. Not needed if `allow_web_search` is on.",
    )


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class CitationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    position: int = Field(description="“[2]” at the end of a line in the answer is position 2.")
    source_type: SourceType = Field(
        description="`documents` has a name and a page. `web` has a URL and a title."
    )
    document_id: uuid.UUID | None = Field(description="Empty if the document was deleted.")
    document_name: str | None = Field(description="The name when the answer was written.")
    page_number: int | None
    url: str | None
    title: str | None
    excerpt: str | None = Field(
        description="The exact words of the source. Empty if the document was deleted."
    )


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: Literal["user", "assistant"]
    content: str
    understood_as: str | None = Field(
        description="Only for follow-up questions: the full question that we searched for."
    )
    mode: AnswerMode | None = Field(description="Only for questions.")
    answer_status: AnswerStatus | None = Field(description="Only for answers.")
    source_type: SourceType | None = Field(
        description="Only for answers. Always show the student when it is `web`."
    )
    web_answer_to: uuid.UUID | None = Field(
        description="Only for web answers: the answer from the documents that was not enough."
    )
    web_query: str | None = Field(
        description="Only for web answers: exactly what the search service received."
    )
    citations: list[CitationResponse]
    created_at: datetime


class ChatResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    conversation: ConversationResponse
    question: MessageResponse
    answer: MessageResponse
    web_search: Literal["no", "ask", "allowed"] = Field(
        description="`ask`: ask the student for permission. `allowed`: their setting allows it. In"
        " both cases the search starts only with `POST /chat/{answer_id}/web-search`."
    )


class ConversationListResponse(BaseModel):
    items: list[ConversationResponse]
    total: int


class ConversationDetailResponse(ConversationResponse):
    messages: list[MessageResponse]


class RenameConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title
