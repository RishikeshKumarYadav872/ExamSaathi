"""Celery application for background jobs. The tasks are in tasks.py."""

import structlog
from celery import Celery

from app.core.config import get_settings
from app.core.logging import configure_logging

settings = get_settings()
configure_logging(settings)
logger = structlog.get_logger()

celery_app = Celery(
    "examsaathi", broker=settings.redis_url.get_secret_value(), include=["app.worker.tasks"]
)
celery_app.conf.update(
    # Job status lives in PostgreSQL (processing_jobs), so Celery stores no results.
    task_ignore_result=True,
    # Only JSON. Python's pickle format can run code when it is loaded.
    task_serializer="json",
    accept_content=["json"],
    # Confirm a job after it finishes, not before. If the worker crashes, the job runs
    # again, so every task must be safe to run twice.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # Their own worker does these, with the key for Gemini. The worker that opens PDFs from
    # strangers has no keys, and a long summary never keeps a new PDF waiting.
    task_routes={"study.*": {"queue": "study"}},
    # Take one job at a time, so a long PDF does not hold others hostage.
    worker_prefetch_multiplier=1,
    # The largest PDFs need many minutes for embeddings on a slow processor. Must stay below
    # one hour: after that, Redis gives an unconfirmed job to another worker.
    task_soft_time_limit=30 * 60,
    task_time_limit=31 * 60,
    broker_connection_retry_on_startup=True,
    broker_connection_timeout=3,
    beat_schedule={
        "requeue-overdue": {
            "task": "documents.requeue_overdue",
            "schedule": 60.0,
            # While the worker is busy with a long PDF, old copies must not pile up.
            "options": {"expires": 50},
        },
        "clean-up": {
            "task": "system.clean_up",
            "schedule": 60 * 60.0,
            "options": {"expires": 3000},
        },
    },
    # Celery would wrap our log lines in its own text, and they would stop being valid JSON.
    worker_redirect_stdouts=False,
)


@celery_app.task(name="system.ping")  # type: ignore[untyped-decorator]
def ping() -> str:
    """Proves that a job can travel from the queue to a worker."""
    logger.info("worker_ping")
    return "pong"
