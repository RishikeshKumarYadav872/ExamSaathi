"""What the API accepts and returns for documents."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

from app.core.names import has_hidden_characters
from app.services.documents import MAX_NAME_LENGTH

DocumentStatus = Literal["pending", "processing", "completed", "failed"]


def _no_hidden_characters(value: str) -> str:
    if has_hidden_characters(value):
        raise ValueError("contains hidden characters")
    return value


DocumentName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NAME_LENGTH),
    AfterValidator(_no_hidden_characters),
]


class DocumentResponse(BaseModel):
    """Leaves out storage_key and sha256: they are internal."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    display_name: str
    size_bytes: int
    mime_type: str
    page_count: int
    status: DocumentStatus
    created_at: datetime


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int


class RenameDocumentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: DocumentName
