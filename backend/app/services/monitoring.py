"""Shows in the logs whether the background work keeps up."""

from datetime import UTC, datetime

import structlog
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_engine
from app.models import EvaluationRun, ProcessingJob, StudyMaterial

logger = structlog.get_logger()

QUEUES: dict[str, type[ProcessingJob] | type[StudyMaterial] | type[EvaluationRun]] = {
    "documents": ProcessingJob,
    "study": StudyMaterial,
    "evaluation": EvaluationRun,
}


def log_queues() -> None:
    """One line for each kind of work that is not finished. Nothing to do means no lines.

    If "oldest_seconds" keeps growing, the worker is too slow or not running at all.
    """
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        for name, job in QUEUES.items():
            query = (
                select(job.status, func.count(), func.min(job.created_at))
                .where(job.status.in_(("pending", "processing")))
                .group_by(job.status)
            )
            rows = session.execute(query).all()
            if rows:
                logger.info(
                    "queue_status",
                    queue=name,
                    oldest_seconds=round((now - min(row[2] for row in rows)).total_seconds()),
                    **{status: count for status, count, _ in rows},
                )
