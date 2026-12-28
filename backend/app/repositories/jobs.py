"""Database queries for processing jobs. Used by the worker, which has no logged-in user."""

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document, ProcessingJob

ACTIVE = ("pending", "processing")


def get_locked(session: Session, job_id: uuid.UUID) -> tuple[ProcessingJob, Document] | None:
    """Load a job and its document, and make others who want to change them wait.

    Everyone locks the document first. If two transactions lock the same things in a
    different order, each can end up waiting for the other forever (a deadlock).
    """
    query = (
        select(Document)
        .join(ProcessingJob, ProcessingJob.document_id == Document.id)
        .where(ProcessingJob.id == job_id)
        .with_for_update(of=Document, key_share=True)
        .execution_options(populate_existing=True)
    )
    document = session.scalars(query).one_or_none()
    if document is None:
        return None
    job = session.get(ProcessingJob, job_id, populate_existing=True)
    return (job, document) if job else None


def list_overdue(session: Session, now: datetime, limit: int) -> Sequence[ProcessingJob]:
    query = (
        select(ProcessingJob)
        .where(ProcessingJob.status.in_(ACTIVE), ProcessingJob.next_check_at <= now)
        .order_by(ProcessingJob.next_check_at)
        .limit(limit)
        .with_for_update(skip_locked=True)  # Two workers never pick the same job here.
    )
    return session.scalars(query).all()
