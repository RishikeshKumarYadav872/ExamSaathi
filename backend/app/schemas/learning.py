"""What the API accepts and returns for study material."""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from app.schemas.documents import DocumentStatus
from app.schemas.search import Question
from app.services.study import FAILURE_MESSAGES, QUEUE_PATIENCE
from app.services.study_content import StudyContent, StudyKind

Page = Annotated[int, Field(ge=1, le=100_000)]


class _OneDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: uuid.UUID
    # Leave both out to use the whole document.
    first_page: Page | None = None
    last_page: Page | None = None

    @model_validator(mode="after")
    def _check_pages(self) -> Self:
        if (self.first_page is None) != (self.last_page is None):
            raise ValueError("give both pages or none")
        if self.first_page and self.last_page and self.last_page < self.first_page:
            raise ValueError("the last page is before the first one")
        return self

    @property
    def pages(self) -> tuple[int, int] | None:
        return (self.first_page, self.last_page) if self.first_page and self.last_page else None


class SummaryRequest(_OneDocument):
    style: Literal["overview", "chapters", "notes"] = Field(
        default="overview",
        description="`overview`: the most important points. `chapters`: the main points of every"
        " chapter. `notes`: detailed revision notes.",
    )


class QuizRequest(_OneDocument):
    type: Literal["multiple_choice", "short_answer", "important_questions"] = "multiple_choice"
    count: int = Field(default=10, ge=1, le=15, description="At most. Weak ones are left out.")


class FlashcardsRequest(_OneDocument):
    count: int = Field(default=10, ge=1, le=30, description="At most. Weak ones are left out.")


class CompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_ids: list[uuid.UUID] = Field(min_length=2, max_length=4)
    topic: Question

    @model_validator(mode="after")
    def _check_different(self) -> Self:
        if len(set(self.document_ids)) != len(self.document_ids):
            raise ValueError("a document cannot be compared with itself")
        return self


class MaterialDocument(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    display_name: str


class MaterialResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: StudyKind
    documents: list[MaterialDocument]
    topic: str | None = Field(description="Only for comparisons.")
    first_page: int | None = Field(description="Empty: the whole document.")
    last_page: int | None
    question_count: int | None = Field(description="How many were asked for.")
    status: DocumentStatus
    steps_done: int
    steps_total: int
    error_code: str | None
    created_at: datetime
    next_check_at: datetime = Field(exclude=True)

    @computed_field(  # type: ignore[prop-decorator]
        description="Only while the limit of the AI service is used up: when the work goes on."
    )
    @property
    def continues_at(self) -> datetime | None:
        # Every normal wait is shorter than QUEUE_PATIENCE, so a longer one is a limit.
        is_long = self.next_check_at > datetime.now(UTC) + QUEUE_PATIENCE
        return self.next_check_at if self.status == "pending" and is_long else None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def error_message(self) -> str | None:
        if self.error_code is None:
            return None
        return FAILURE_MESSAGES.get(self.error_code, FAILURE_MESSAGES["STUDY_FAILED"])


class MaterialSection(BaseModel):
    title: str | None = Field(description="Empty if only the pages are known.")
    first_page: int | None
    last_page: int | None
    items: list[StudyContent] = Field(
        description="Empty if nothing in this section passed the checks."
    )


class MaterialDetailResponse(MaterialResponse):
    sections: list[MaterialSection] = Field(description="Empty until the status is `completed`.")


class MaterialListResponse(BaseModel):
    items: list[MaterialResponse]
    total: int
