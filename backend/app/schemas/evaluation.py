"""What the API accepts and returns for measurements."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.evaluation.measures import AnswerScore, SearchScores, Summary
from app.schemas.documents import DocumentStatus
from app.services.evaluation import FAILURE_MESSAGES

RunMethod = Literal["vector", "keywords", "hybrid", "hybrid+"]


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["search", "answers"] = Field(
        description="`search`: compares all four ways to search. Free. `answers`: lets Gemini"
        " answer all questions, which uses many calls."
    )
    method: RunMethod = Field(
        default="hybrid+", description="How passages are found. Only for `answers`."
    )
    judge: bool = Field(
        default=True,
        description="Also grade the answers with RAGAS. Only for `answers`. Costs about three"
        " times more calls.",
    )


class RunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: Literal["search", "answers"]
    method: RunMethod | None
    with_judge: bool
    status: DocumentStatus
    steps_done: int
    steps_total: int
    error_code: str | None
    settings: dict[str, Any]
    git_commit: str
    created_at: datetime
    finished_at: datetime | None
    summary: Summary | None = Field(description="Empty until the first question is measured.")

    @computed_field  # type: ignore[prop-decorator]
    @property
    def error_message(self) -> str | None:
        if self.error_code is None:
            return None
        return FAILURE_MESSAGES.get(self.error_code, FAILURE_MESSAGES["EVALUATION_FAILED"])


class QuestionResult(BaseModel):
    id: str
    type: str
    split: Literal["development", "test"]
    question: str
    expected: str
    # One of the two, depending on the kind of the run.
    search: SearchScores | None = None
    answer: AnswerScore | None = None


class RunDetailResponse(RunResponse):
    results: list[QuestionResult]


class RunListResponse(BaseModel):
    items: list[RunResponse]
    # Without a key for Gemini, only search can be measured.
    can_measure_answers: bool
