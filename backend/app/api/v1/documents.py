"""Upload and manage your own documents."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from starlette.datastructures import UploadFile

from app.api.deps import CurrentUser, SessionDep
from app.api.routing import ReleasingRoute
from app.core.errors import AppError
from app.core.rate_limit import RateLimit, enforce
from app.models import Document
from app.schemas.documents import (
    ChapterListResponse,
    ChapterResponse,
    ChunkListResponse,
    ChunkResponse,
    DocumentListResponse,
    DocumentResponse,
    DocumentStatus,
    RenameDocumentRequest,
)
from app.services import documents

router = APIRouter(prefix="/documents", tags=["documents"], route_class=ReleasingRoute)

UPLOAD_PER_USER = RateLimit("upload-user", limit=100, window_seconds=60 * 60)

UPLOAD_BODY = {
    "required": True,
    "content": {
        "multipart/form-data": {
            "schema": {
                "type": "object",
                "required": ["file"],
                "properties": {"file": {"type": "string", "format": "binary"}},
            }
        }
    },
}


@router.post(
    "/upload",
    status_code=202,
    response_model=DocumentResponse,
    summary="Upload one PDF",
    openapi_extra={"requestBody": UPLOAD_BODY},
)
async def upload(request: Request, user: CurrentUser, session: SessionDep) -> Document:
    """Send one file per request. To upload several, send several requests."""
    # FastAPI normally reads the whole body before it checks the login, so a stranger could
    # make us store huge files. We read it ourselves, after the login and rate limit checks.
    await run_in_threadpool(enforce, UPLOAD_PER_USER, str(user.id))
    # A slow upload can take minutes. Give the database connection back until we need it.
    await run_in_threadpool(session.commit)

    async with request.form(max_files=1, max_fields=0) as form:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise AppError("FILE_MISSING", "Choose a PDF file to upload.", 422)
        return await run_in_threadpool(
            documents.upload, session, user.id, file.filename or "", file.file
        )


@router.get("", summary="List your documents, newest first")
def list_documents(
    user: CurrentUser,
    session: SessionDep,
    status: DocumentStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> DocumentListResponse:
    items, total = documents.list_page(session, user.id, status=status, limit=limit, offset=offset)
    return DocumentListResponse(
        items=[DocumentResponse.model_validate(item) for item in items], total=total
    )


@router.get("/{document_id}", response_model=DocumentResponse, summary="View one document")
def get_document(document_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Document:
    return documents.get(session, user.id, document_id)


@router.patch("/{document_id}", response_model=DocumentResponse, summary="Rename a document")
def rename_document(
    document_id: uuid.UUID, body: RenameDocumentRequest, user: CurrentUser, session: SessionDep
) -> Document:
    return documents.rename(session, user.id, document_id, body.display_name)


@router.delete("/{document_id}", status_code=204, summary="Delete a document and its file")
def delete_document(document_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    documents.delete(session, user.id, document_id)


@router.post(
    "/{document_id}/retry",
    status_code=202,
    response_model=DocumentResponse,
    summary="Process a failed document again",
)
def retry_document(document_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Document:
    enforce(UPLOAD_PER_USER, str(user.id))  # It costs as much work as an upload.
    return documents.retry(session, user.id, document_id)


@router.get("/{document_id}/chunks", summary="See the text we extracted, piece by piece")
def list_chunks(
    document_id: uuid.UUID,
    user: CurrentUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> ChunkListResponse:
    items, total = documents.list_chunks(session, user.id, document_id, limit=limit, offset=offset)
    return ChunkListResponse(
        items=[ChunkResponse.model_validate(item) for item in items], total=total
    )


@router.get("/{document_id}/chapters", summary="See the chapters we found")
def list_chapters(
    document_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ChapterListResponse:
    """From the bookmarks of the PDF, or from headings such as "Unit 3". Often there are none."""
    chapters = documents.list_chapters(session, user.id, document_id)
    return ChapterListResponse(
        items=[
            ChapterResponse(title=title, first_page=first, last_page=last)
            for title, first, last in chapters
        ]
    )


@router.get("/{document_id}/file", response_class=FileResponse, summary="Get the PDF itself")
def get_document_file(
    document_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> FileResponse:
    """Supports range requests, so a PDF viewer can load only the pages it shows."""
    path = documents.file_path(session, user.id, document_id)
    return FileResponse(
        path,
        media_type=documents.PDF_MIME_TYPE,
        headers={
            "Content-Disposition": "inline",
            "Cache-Control": "private, no-store",  # Shared computers must not keep a copy.
            "X-Content-Type-Options": "nosniff",  # Never treat the file as a web page.
        },
    )
