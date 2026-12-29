"""What study material is made of. Stored as JSON, and returned by the API in the same shape.

Every fact has sources, and a source always holds our own text and page, never a copy by the
language model.
"""

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter

StudyKind = Literal[
    "overview",
    "chapters",
    "notes",
    "important_questions",
    "short_answer",
    "multiple_choice",
    "flashcards",
    "comparison",
]


class StudySource(BaseModel):
    document_id: uuid.UUID
    page_number: int
    excerpt: str = Field(description="The exact words of the document.")


class Point(BaseModel):
    """One fact in a summary, or one entry in revision notes."""

    type: Literal["point"] = "point"
    term: str | None = Field(default=None, description="Only in notes: what the entry is about.")
    text: str
    sources: list[StudySource]


class OpenQuestion(BaseModel):
    """A question with its answer: also a flashcard, whose front is the question."""

    type: Literal["question"] = "question"
    question: str
    answer: list[Point]


class ChoiceQuestion(BaseModel):
    type: Literal["choice"] = "choice"
    question: str
    options: list[str]
    correct: int = Field(description="Position in `options`. The first one is 0.")
    sources: list[StudySource]


class ComparedDocument(BaseModel):
    document_id: uuid.UUID
    points: list[Point] = Field(
        description="Empty if we found nothing in this document. It can still be there."
    )


class ComparedAspect(BaseModel):
    type: Literal["aspect"] = "aspect"
    aspect: str
    documents: list[ComparedDocument]
    relation: Literal["same", "different", "conflict"] | None = Field(
        description="`conflict`: they cannot both be right. Empty if only one document has it."
    )


StudyContent = Annotated[
    Point | OpenQuestion | ChoiceQuestion | ComparedAspect, Field(discriminator="type")
]
read_content: TypeAdapter[StudyContent] = TypeAdapter(StudyContent)
