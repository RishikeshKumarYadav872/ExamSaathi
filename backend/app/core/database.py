"""Database engine shared by the API and the worker.

We use normal (synchronous) SQLAlchemy. FastAPI runs normal `def` endpoints in a thread
pool, so they do not block each other, and Celery tasks can reuse the same code.
"""

import uuid
from collections.abc import Iterator
from functools import lru_cache
from typing import Any

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.orm import Session

from app.core.config import get_settings

# A query that takes longer than this is broken. Without limits, it would keep its connection
# and its locks, and after a few of them nobody could work any more.
TIME_LIMITS = """
    SET statement_timeout = '30s';
    SET lock_timeout = '10s';
    SET idle_in_transaction_session_timeout = '60s'
"""
_ACT_AS = text(
    "SELECT set_config('app.student_id', :id, true), set_config('role', 'examsaathi_student', true)"
)


@lru_cache
def get_engine() -> Engine:
    """Create the engine once. It keeps a small pool of open connections to reuse."""
    settings = get_settings()
    engine = create_engine(
        settings.database_url.get_secret_value(),
        # Requests do not hold a connection while they wait for a model, so few are enough.
        pool_size=settings.database_connections,
        max_overflow=0,
        pool_timeout=10,
        pool_pre_ping=True,  # Replace connections that died, e.g. after a database restart.
        # Database errors would otherwise repeat values, such as document text, in our logs.
        hide_parameters=True,
        connect_args={"connect_timeout": 3},
    )
    event.listen(engine, "connect", _set_time_limits)
    return engine


def _set_time_limits(connection: Any, _record: object) -> None:
    connection.execute(TIME_LIMITS)
    connection.commit()


def get_session() -> Iterator[Session]:
    """One session per request. Services call commit(); anything not committed is undone."""
    # expire_on_commit=False: objects stay readable after commit without another query.
    with Session(get_engine(), expire_on_commit=False) as session:
        yield session


def act_as(session: Session, user_id: uuid.UUID) -> None:
    """From now on, PostgreSQL shows this session only what belongs to this student.

    Our queries ask for the right user anyway. But if one of them forgets it some day, the
    result is an empty list and not somebody else's notes.
    """
    session.info["student_id"] = str(user_id)
    if session.in_transaction():
        session.connection().execute(_ACT_AS, {"id": str(user_id)})


@event.listens_for(Session, "after_begin")
def _limit_new_transaction(session: Session, _transaction: object, connection: Connection) -> None:
    # Both settings end with their transaction. So a connection that goes back to the pool never
    # remembers a student, and every new transaction needs them again.
    if student_id := session.info.get("student_id"):
        connection.execute(_ACT_AS, {"id": student_id})
