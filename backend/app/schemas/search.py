"""What the API accepts and returns for search."""

import uuid
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints


def _remove_null_characters(value: object) -> object:
    # PostgreSQL cannot store them, and nobody types them on purpose.
    return value.replace("\x00", "") if isinstance(value, str) else value


Question = Annotated[
    str,
    # Stays first. After the next line, Pydantic would count spaces before it removes them.
    StringConstraints(strip_whitespace=True, min_length=2, max_length=1000),
    BeforeValidator(_remove_null_characters),  # "Before" makes this run first.
]
DocumentSelection = Annotated[list[uuid.UUID], Field(min_length=1, max_length=50)]


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Question
    # Leave it out to search all your documents.
    document_ids: DocumentSelection | None = None
    limit: Annotated[int, Field(ge=1, le=30)] = 10


class SearchResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID
    document_name: str
    page_number: int
    content: str
    similarity: float = Field(
        description="How close the meaning is. The results are not sorted by it, because exact"
        " words count too. A high value does not prove that the text answers the question."
    )


class SearchResponse(BaseModel):
    items: list[SearchResult]
