"""Background tasks. They only call services, so the same code can be tested directly."""

import uuid

import structlog

from app.services import jobs, processing, study_work
from app.worker.celery_app import celery_app
from app.worker.queue import MAKE_STUDY_MATERIAL, PROCESS_DOCUMENT, REQUEUE_OVERDUE


@celery_app.task(name=PROCESS_DOCUMENT)  # type: ignore[untyped-decorator]
def process_document(job_id: str) -> None:
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(job_id=job_id)
    processing.process(uuid.UUID(job_id))


@celery_app.task(name=REQUEUE_OVERDUE)  # type: ignore[untyped-decorator]
def requeue_overdue() -> None:
    structlog.contextvars.clear_contextvars()
    jobs.requeue_overdue()
    study_work.requeue_overdue()


@celery_app.task(name=MAKE_STUDY_MATERIAL)  # type: ignore[untyped-decorator]
def make_study_material(material_id: str) -> None:
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(material_id=material_id)
    study_work.make(uuid.UUID(material_id))
