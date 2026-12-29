"""How our endpoints run."""

from collections.abc import Callable
from functools import wraps
from typing import Any

from fastapi.routing import APIRoute
from sqlalchemy.orm import Session


class ReleasingRoute(APIRoute):
    """Gives the database connection back as soon as an endpoint is done.

    FastAPI builds the reply in another thread and closes the session only after that. Until
    then the request would keep its connection while it waits for a free thread. But the threads
    may all be waiting for a connection, and then nobody could go on.
    """

    def __init__(self, path: str, endpoint: Callable[..., Any], **options: Any) -> None:
        super().__init__(path, _releasing(endpoint), **options)


def _releasing(endpoint: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(endpoint)
    def run(*args: Any, **kwargs: Any) -> Any:
        result = endpoint(*args, **kwargs)
        session = kwargs.get("session")
        if isinstance(session, Session):
            session.commit()  # Services have saved everything already. This only ends the reading.
        return result

    return run
