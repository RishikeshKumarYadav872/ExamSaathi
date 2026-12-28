"""Puts work into the queue. The API uses this, so it never imports the slow worker code."""

import uuid

from app.worker.celery_app import celery_app

PROCESS_DOCUMENT = "documents.process"
REQUEUE_OVERDUE = "documents.requeue_overdue"


def send_process_document(job_id: uuid.UUID) -> None:
    # Fail at once if Redis is down. The job is in the database, so it is not lost.
    celery_app.send_task(PROCESS_DOCUMENT, args=[str(job_id)], retry=False)
