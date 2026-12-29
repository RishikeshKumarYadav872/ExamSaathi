"""Rules for a student's documents."""

import hashlib
import shutil
import tempfile
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import BinaryIO

import structlog
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.names import file_name_to_title
from app.ingestion import pdf_reader
from app.models import Document, DocumentChunk, ProcessingJob
from app.providers.storage import get_storage, new_storage_key
from app.repositories import chunks, documents, study, users
from app.services import jobs

logger = structlog.get_logger()

PDF_MIME_TYPE = "application/pdf"
MAX_NAME_LENGTH = 200


def upload(session: Session, user_id: uuid.UUID, file_name: str, source: BinaryIO) -> Document:
    """Check a file and store it. The cheap checks come first."""
    settings = get_settings()
    with tempfile.TemporaryDirectory(prefix="examsaathi-") as folder:
        path = Path(folder) / "upload.pdf"
        with path.open("wb") as target:
            shutil.copyfileobj(source, target)

        size = path.stat().st_size
        if size == 0:
            raise AppError("FILE_EMPTY", "This file is empty.", 422)
        if size > settings.max_upload_bytes:
            megabytes = settings.max_upload_bytes // (1024 * 1024)
            raise AppError("FILE_TOO_LARGE", f"The largest allowed file is {megabytes} MB.", 413)
        with path.open("rb") as file:
            # The content decides. A file name or a browser's Content-Type can say anything.
            if not pdf_reader.looks_like_pdf(file.read(1024)):
                raise AppError("NOT_A_PDF", "Only PDF files are supported.", 415)
            file.seek(0)
            sha256 = hashlib.file_digest(file, "sha256").hexdigest()

        existing = documents.get_by_hash(session, user_id, sha256)
        session.commit()  # Give the connection back before the slow part.
        if existing:
            raise _duplicate(existing)

        page_count = pdf_reader.count_pages(path)
        if page_count > settings.max_pdf_pages:
            raise AppError(
                "TOO_MANY_PAGES",
                f"The largest allowed PDF has {settings.max_pdf_pages} pages.",
                422,
            )

        document = Document(
            user_id=user_id,
            display_name=file_name_to_title(file_name, MAX_NAME_LENGTH),
            storage_key=new_storage_key(user_id),
            sha256=sha256,
            size_bytes=size,
            mime_type=PDF_MIME_TYPE,
            page_count=page_count,
        )
        # File first, then the database row. If we crash in between, we have an unused
        # file. The other way round, a student would see a document that cannot open.
        get_storage().save(document.storage_key, path)

    try:
        job = _insert(session, document)
    except BaseException:
        session.rollback()
        _delete_file(document.storage_key)
        raise
    logger.info("document_uploaded", document_id=str(document.id), size_bytes=size)
    jobs.submit(session, job)
    return document


def _insert(session: Session, document: Document) -> ProcessingJob:
    # One upload per user at a time from here on. Without this lock, two uploads could
    # both count 49 documents and both be added.
    users.get_locked(session, document.user_id)
    limit = get_settings().max_documents_per_user
    if documents.count(session, document.user_id) >= limit:
        raise AppError(
            "DOCUMENT_LIMIT_REACHED",
            f"You can keep up to {limit} documents. Delete one to add another.",
            409,
        )
    session.add(document)
    try:
        session.flush()  # Sends the document, so that it has an ID.
        # In the same transaction: a document can never exist without its job.
        job = jobs.create(session, document.id)
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        # The same file was uploaded twice at the same moment, and the other one won.
        existing = documents.get_by_hash(session, document.user_id, document.sha256)
        if existing is None:
            raise
        raise _duplicate(existing) from exc
    return job


def retry(session: Session, user_id: uuid.UUID, document_id: uuid.UUID) -> Document:
    """Process a failed document again."""
    # Locked, so two clicks at the same moment cannot create two jobs.
    document = documents.get(session, user_id, document_id, lock=True)
    if document is None:
        raise not_found()
    if document.status != "failed":
        raise AppError("DOCUMENT_NOT_FAILED", "Only a failed document can be retried.", 409)
    document.status = "pending"
    document.error_code = None
    job = jobs.create(session, document.id)
    session.commit()
    jobs.submit(session, job)
    return document


def list_chapters(
    session: Session, user_id: uuid.UUID, document_id: uuid.UUID
) -> list[tuple[str, int, int]]:
    """Title, first and last page of every chapter."""
    document = get(session, user_id, document_id)
    chapters = document.chapters or []
    ends = [chapter["first_page"] - 1 for chapter in chapters[1:]] + [document.page_count]
    return [(c["title"], c["first_page"], end) for c, end in zip(chapters, ends, strict=False)]


def list_chunks(
    session: Session, user_id: uuid.UUID, document_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[Sequence[DocumentChunk], int]:
    get(session, user_id, document_id)
    return chunks.list_page(session, user_id, document_id, limit=limit, offset=offset)


def get(session: Session, user_id: uuid.UUID, document_id: uuid.UUID) -> Document:
    document = documents.get(session, user_id, document_id)
    if document is None:
        raise not_found()
    return document


def list_page(
    session: Session, user_id: uuid.UUID, *, status: str | None, limit: int, offset: int
) -> tuple[Sequence[Document], int]:
    items = documents.list_page(session, user_id, status=status, limit=limit, offset=offset)
    return items, documents.count(session, user_id, status)


def rename(session: Session, user_id: uuid.UUID, document_id: uuid.UUID, name: str) -> Document:
    document = get(session, user_id, document_id)
    document.display_name = name
    session.commit()
    return document


def delete(session: Session, user_id: uuid.UUID, document_id: uuid.UUID) -> None:
    # Locked, so that no answer that is being saved right now can add a new quote in between.
    document = documents.get(session, user_id, document_id, lock=True)
    if document is None:
        raise not_found()
    documents.erase_excerpts(session, document)
    study.delete_made_from(session, document)
    session.delete(document)
    session.commit()
    _delete_file(document.storage_key)
    logger.info("document_deleted", document_id=str(document_id))


def file_path(session: Session, user_id: uuid.UUID, document_id: uuid.UUID) -> Path:
    document = get(session, user_id, document_id)
    session.commit()  # A slow download must not keep a database connection busy.
    return get_storage().get_path(document.storage_key)


def _delete_file(storage_key: str) -> None:
    try:
        get_storage().delete(storage_key)
    except OSError as exc:
        # The document is already gone for the student. Keep a trace for cleaning up.
        logger.error("file_not_deleted", storage_key=storage_key, error_type=type(exc).__name__)


def not_found() -> AppError:
    # The same answer for "does not exist" and "belongs to someone else".
    return AppError("DOCUMENT_NOT_FOUND", "This document does not exist.", 404)


def _duplicate(existing: Document) -> AppError:
    return AppError(
        "DUPLICATE_DOCUMENT",
        f"You already uploaded this file as “{existing.display_name}”.",
        409,
        details={"document_id": str(existing.id)},
    )
