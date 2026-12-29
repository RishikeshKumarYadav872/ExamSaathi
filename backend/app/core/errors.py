"""One error shape for the whole API.

Every error looks like:
    {"error": {"code": "...", "message": "...", "request_id": "..."}}

Some errors add "details" that the frontend can use, such as the ID of a duplicate.

The message is safe to show to users. Technical details go only to the logs, where
request_id finds them.
"""

from http import HTTPStatus

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.exceptions import HTTPException

logger = structlog.get_logger()


class AppError(Exception):
    """Base class for expected errors. Services raise it; it knows nothing about HTTP requests."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        headers: dict[str, str] | None = None,
        details: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.headers = headers
        self.details = details


def error_body(
    code: str, message: str, request_id: str | None, details: dict[str, str] | None = None
) -> dict[str, dict[str, object]]:
    error: dict[str, object] = {"code": code, "message": message, "request_id": request_id}
    if details:
        error["details"] = details
    return {"error": error}


def error_response(
    status_code: int,
    code: str,
    message: str,
    request_id: str | None,
    headers: dict[str, str] | None = None,
    details: dict[str, str] | None = None,
) -> JSONResponse:
    body = error_body(code, message, request_id, details)
    return JSONResponse(body, status_code=status_code, headers=headers)


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _handle_app_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)  # noqa: S101 - narrows the type for mypy
    return error_response(
        exc.status_code, exc.code, exc.message, _request_id(request), exc.headers, exc.details
    )


def _handle_http_exception(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)  # noqa: S101
    status = HTTPStatus(exc.status_code)
    return error_response(
        exc.status_code, status.name, status.phrase, _request_id(request), dict(exc.headers or {})
    )


def _handle_database_error(request: Request, exc: Exception) -> JSONResponse:
    """The database is down, or every connection is busy. Trying again later can help, so this is
    not "something went wrong". Only the type: the text can contain addresses and names."""
    logger.error("database_unavailable", error_type=type(exc).__name__)
    return error_response(
        503,
        "SERVICE_UNAVAILABLE",
        "The service is busy. Please try again soon.",
        _request_id(request),
        {"Retry-After": "5"},
    )


def _handle_validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    # Name the bad fields, but never repeat the values: one of them could be a password.
    fields = sorted({".".join(str(part) for part in error["loc"]) for error in exc.errors()})
    return error_response(
        422, "VALIDATION_ERROR", f"Invalid input: {', '.join(fields)}", _request_id(request)
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _handle_app_error)
    app.add_exception_handler(HTTPException, _handle_http_exception)
    app.add_exception_handler(OperationalError, _handle_database_error)
    app.add_exception_handler(PoolTimeout, _handle_database_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
