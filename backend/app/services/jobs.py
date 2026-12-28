"""Creates processing jobs and makes sure none is forgotten.

PostgreSQL knows what must be done; Redis only tells a worker quickly. Whatever goes wrong
(Redis is down, a message is lost, a worker crashes), next_check_at passes and the job is
queued again.
"""

import uuid
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy.orm import Session

from app.core.database import get_engine
from app.models import ProcessingJob
from app.repositories import jobs
from app.worker import queue

logger = structlog.get_logger()

# How long a queued job may wait for a worker before we queue it again.
QUEUE_PATIENCE = timedelta(minutes=10)


def create(session: Session, document_id: uuid.UUID) -> ProcessingJob:
    """Add the job in the caller's transaction, together with the document."""
    job = ProcessingJob(document_id=document_id, next_check_at=datetime.now(UTC) + QUEUE_PATIENCE)
    session.add(job)
    return job


def submit(session: Session, job: ProcessingJob) -> None:
    """Tell a worker. Call this after the commit, or a worker could look too early."""
    try:
        queue.send_process_document(job.id)
    except Exception as exc:  # The upload succeeded, so this must never look like a failure.
        logger.warning("job_not_queued", job_id=str(job.id), error_type=type(exc).__name__)
        job.next_check_at = datetime.now(UTC)
        session.commit()


def requeue_overdue() -> int:
    """Runs every minute. Queues jobs again that should have been finished by now."""
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        overdue = jobs.list_overdue(session, now, limit=100)
        for job in overdue:
            # A message too many is harmless: the worker skips jobs that are finished.
            queue.send_process_document(job.id)
            job.next_check_at = now + QUEUE_PATIENCE
        session.commit()
    if overdue:
        logger.warning("jobs_requeued", count=len(overdue))
    return len(overdue)
