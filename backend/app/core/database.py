"""Database engine shared by the API and the worker.

We use normal (synchronous) SQLAlchemy. FastAPI runs normal `def` endpoints in a thread
pool, so they do not block each other, and Celery tasks can reuse the same code.
"""

from functools import lru_cache

from sqlalchemy import Engine, create_engine

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    """Create the engine once. It keeps a small pool of open connections to reuse."""
    return create_engine(
        get_settings().database_url.get_secret_value(),
        pool_pre_ping=True,  # Replace connections that died, e.g. after a database restart.
        connect_args={"connect_timeout": 3},
    )
