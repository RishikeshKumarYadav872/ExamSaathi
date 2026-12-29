"""Database queries for evaluation runs. They belong to the whole app, not to one user, so
the endpoints must check that an admin is asking."""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import EvaluationResult, EvaluationRun

ACTIVE = ("pending", "processing")
# Any number, but nobody else may use the same one for a PostgreSQL advisory lock.
START_LOCK = 20261229


def lock_starting(session: Session) -> None:
    """One at a time, until the end of the transaction. Otherwise two requests at the same
    moment could both see that nothing is running."""
    session.execute(select(func.pg_advisory_xact_lock(START_LOCK)))


def has_active(session: Session) -> bool:
    query = select(EvaluationRun.id).where(EvaluationRun.status.in_(ACTIVE)).limit(1)
    return session.scalar(query) is not None


def get(session: Session, run_id: uuid.UUID) -> EvaluationRun | None:
    return session.get(EvaluationRun, run_id)


def get_locked(session: Session, run_id: uuid.UUID) -> EvaluationRun | None:
    query = select(EvaluationRun).where(EvaluationRun.id == run_id)
    query = query.with_for_update().execution_options(populate_existing=True)
    return session.scalars(query).one_or_none()


def list_newest(session: Session, limit: int) -> Sequence[EvaluationRun]:
    query = select(EvaluationRun).order_by(EvaluationRun.created_at.desc(), EvaluationRun.id.desc())
    return session.scalars(query.limit(limit)).all()


def list_overdue(session: Session, now: datetime) -> Sequence[EvaluationRun]:
    query = (
        select(EvaluationRun)
        .where(EvaluationRun.status.in_(ACTIVE), EvaluationRun.next_check_at <= now)
        .with_for_update(skip_locked=True)
    )
    return session.scalars(query).all()


def load_scores(session: Session, run_id: uuid.UUID) -> dict[str, dict[str, Any]]:
    """The scores for each question that is already measured."""
    query = select(EvaluationResult).where(EvaluationResult.run_id == run_id)
    return {result.question_id: result.scores for result in session.scalars(query)}


def save_scores(
    session: Session, run_id: uuid.UUID, question_id: str, scores: dict[str, Any]
) -> None:
    """Adds a result, or replaces it when the judge has graded the answer."""
    query = select(EvaluationResult).where(
        EvaluationResult.run_id == run_id, EvaluationResult.question_id == question_id
    )
    result = session.scalars(query).one_or_none()
    if result is None:
        session.add(EvaluationResult(run_id=run_id, question_id=question_id, scores=scores))
    else:
        result.scores = scores
