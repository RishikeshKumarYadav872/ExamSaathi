"""Turns an uploaded PDF into chunks with embeddings. Runs in the worker.

Celery may deliver the same job twice, and a worker can die at any moment. So:
1. Claim the job, which counts the attempt.
2. Do the slow work without holding any database connection.
   While it takes long, report regularly that we are still alive.
3. Save everything in one transaction, but only if this attempt is still the current one.
"""

import traceback
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import batched

import numpy as np
import structlog
from sqlalchemy.orm import Session

from app.core.database import get_engine
from app.ingestion import pdf_reader
from app.ingestion.chapters import find_chapters
from app.ingestion.chunk import split_pages
from app.ingestion.clean import clean_pages, has_text
from app.ingestion.failures import UnusableDocument
from app.ingestion.types import Chapter, Chunk
from app.models import Document, ProcessingJob
from app.providers import embeddings
from app.providers.storage import get_storage
from app.repositories import chunks as chunks_repository
from app.repositories import jobs

logger = structlog.get_logger()

# Waiting time after the first and second failure. After the third attempt we give up.
RETRY_DELAYS = (timedelta(minutes=1), timedelta(minutes=5))
MAX_ATTEMPTS = len(RETRY_DELAYS) + 1
# A worker that did not report for this long is dead. Longer than its longest silent step,
# reading a PDF, which is stopped after 5 minutes.
WORK_PATIENCE = timedelta(minutes=15)
# The worker reports after this many chunks. On a slow processor that is about 20 seconds.
CHUNKS_PER_REPORT = 64


@dataclass(frozen=True)
class Claim:
    job_id: uuid.UUID
    attempt: int
    storage_key: str


def process(job_id: uuid.UUID) -> None:
    claim = _claim(job_id)
    if claim is None:
        return
    try:
        path = get_storage().get_path(claim.storage_key)
        raw_pages = pdf_reader.extract_pages(path)
        chapters = find_chapters(raw_pages, pdf_reader.read_outline(path))
        pages = clean_pages(raw_pages)
        pages_with_text = sum(has_text(page) for page in pages)
        if pages_with_text == 0:
            raise UnusableDocument("NO_TEXT_FOUND")
        chunks = split_pages(pages)
        vectors = _embed(claim, chunks)
        if vectors is not None:
            _save(claim, chunks, vectors, pages_with_text, chapters)
    except UnusableDocument as exc:
        _record_failure(claim, exc.code)
    except Exception as exc:
        # Not the message: a database error can repeat the student's text.
        logger.error(
            "processing_error",
            attempt=claim.attempt,
            error_type=type(exc).__name__,
            stack="".join(traceback.format_tb(exc.__traceback__)),
        )
        if claim.attempt < MAX_ATTEMPTS:
            _wait_for_retry(claim)
        else:
            _record_failure(claim, "PROCESSING_FAILED")


def _claim(job_id: uuid.UUID) -> Claim | None:
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        found = jobs.get_locked(session, job_id)
        if found is None:
            logger.info("job_skipped", reason="deleted")
            return None
        job, document = found
        if job.status not in jobs.ACTIVE:
            logger.info("job_skipped", reason=job.status)
            return None
        if job.attempts >= MAX_ATTEMPTS:
            # Every attempt ended without a result, so this PDF probably crashes the worker.
            _finish(job, document, "failed", "PROCESSING_FAILED")
            session.commit()
            logger.error("job_gave_up", attempts=job.attempts)
            return None
        job.attempts += 1
        job.status = document.status = "processing"
        job.started_at = now
        job.next_check_at = now + WORK_PATIENCE
        claim = Claim(job.id, job.attempts, document.storage_key)
        session.commit()
        return claim


def _get_current(session: Session, claim: Claim) -> tuple[ProcessingJob, Document] | None:
    """Lock the job, but only if this attempt may still write its result.

    The student may have deleted the document. Or this worker was so slow that another one
    took over; then only the newer attempt counts.
    """
    found = jobs.get_locked(session, claim.job_id)
    if found and found[0].status == "processing" and found[0].attempts == claim.attempt:
        return found
    logger.info("result_discarded", attempt=claim.attempt)
    return None


def _embed(claim: Claim, chunks: list[Chunk]) -> embeddings.Vectors | None:
    """Returns nothing if the result is no longer wanted. Then the rest would be wasted work."""
    parts = []
    for batch in batched(chunks, CHUNKS_PER_REPORT, strict=False):
        if not _report_alive(claim):
            return None
        parts.append(embeddings.embed_passages([chunk.content for chunk in batch]))
    return np.concatenate(parts)


def _report_alive(claim: Claim) -> bool:
    with Session(get_engine()) as session:
        current = _get_current(session, claim)
        if current is None:
            return False
        current[0].next_check_at = datetime.now(UTC) + WORK_PATIENCE
        session.commit()
        return True


def _save(
    claim: Claim,
    chunks: list[Chunk],
    vectors: embeddings.Vectors,
    pages_with_text: int,
    chapters: list[Chapter],
) -> None:
    with Session(get_engine()) as session:
        current = _get_current(session, claim)
        if current is None:
            return
        job, document = current
        chunks_repository.replace(session, document, chunks, vectors)
        document.pages_with_text = pages_with_text
        document.chapters = [chapter._asdict() for chapter in chapters]
        _finish(job, document, "completed")
        session.commit()
    logger.info("document_processed", chunks=len(chunks), pages_with_text=pages_with_text)


def _record_failure(claim: Claim, error_code: str) -> None:
    with Session(get_engine()) as session:
        current = _get_current(session, claim)
        if current is None:
            return
        _finish(*current, "failed", error_code)
        session.commit()
    logger.warning("document_failed", error_code=error_code)


def _wait_for_retry(claim: Claim) -> None:
    with Session(get_engine()) as session:
        current = _get_current(session, claim)
        if current is None:
            return
        job, document = current
        job.status = document.status = "pending"
        job.next_check_at = datetime.now(UTC) + RETRY_DELAYS[claim.attempt - 1]
        session.commit()


def _finish(
    job: ProcessingJob, document: Document, status: str, error_code: str | None = None
) -> None:
    job.status = document.status = status
    job.error_code = document.error_code = error_code
    job.finished_at = datetime.now(UTC)
