"""Health endpoints.

/health: is this process running? If not, restart it.
/ready:  can it do useful work? If not, send no traffic, but do not restart it.
"""

from collections.abc import Callable
from typing import Literal

import structlog
from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import text

from app.core.database import get_engine
from app.core.redis import get_redis

router = APIRouter(tags=["health"])
logger = structlog.get_logger()

CheckResult = Literal["ok", "error"]


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class ReadyResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, CheckResult]


def check_database() -> None:
    with get_engine().connect() as connection:
        connection.execute(text("SELECT 1"))


def check_redis() -> None:
    get_redis().ping()


def _run(name: str, check: Callable[[], None]) -> CheckResult:
    try:
        check()
    except Exception as exc:  # Any failure at all means "not ready".
        # Only the error type: the full text can contain host names and user names.
        logger.warning("readiness_check_failed", check=name, error_type=type(exc).__name__)
        return "error"
    return "ok"


@router.get("/health", summary="Is the process running?")
def health() -> HealthResponse:
    return HealthResponse()


@router.get(
    "/ready",
    summary="Are the database and Redis reachable?",
    responses={503: {"model": ReadyResponse, "description": "A dependency is unavailable"}},
)
def ready(response: Response) -> ReadyResponse:
    checks = {"database": _run("database", check_database), "redis": _run("redis", check_redis)}
    is_ready = all(result == "ok" for result in checks.values())
    if not is_ready:
        response.status_code = 503
    return ReadyResponse(status="ready" if is_ready else "not_ready", checks=checks)
