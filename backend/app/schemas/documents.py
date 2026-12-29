"""What the API accepts and returns for documents."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints, computed_field

from app.core.names import reject_hidden_characters
from app.ingestion.failures import FAILURE_MESSAGES
from app.services.documents import MAX_NAME_LENGTH

DocumentStatus = Literal["pending", "processing", "completed", "failed"]


DocumentName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NAME_LENGTH),
    AfterValidator(reject_hidden_characters),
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
    error_code: str | None
    # After processing. Fewer than page_count means that some pages are only pictures.
    pages_with_text: int | None
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def error_message(self) -> str | None:
        if self.error_code is None:
            return None
        return FAILURE_MESSAGES.get(self.error_code, FAILURE_MESSAGES["PROCESSING_FAILED"])


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int


class ChunkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    page_number: int
    chunk_index: int
    content: str
    token_count: int


class ChunkListResponse(BaseModel):
    items: list[ChunkResponse]
    total: int


class ChapterResponse(BaseModel):
    title: str
    first_page: int
    last_page: int


class ChapterListResponse(BaseModel):
    items: list[ChapterResponse]


class RenameDocumentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: DocumentName
