"""Gives every request an ID, logs it once, and hides unexpected errors from users."""

import time
import uuid

import structlog
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_response

logger = structlog.get_logger()

# Health checks run every few seconds and would bury the useful log lines.
QUIET_PATHS = {"/health", "/ready"}


class RequestContextMiddleware:
    """Plain ASGI middleware.

    Starlette's simpler BaseHTTPMiddleware has known limits around streaming and
    context variables. Chat answers will be streamed, so we use the plain form.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Always our own ID. Accepting one from the client would let it write into our logs.
        request_id = uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)

        started = time.perf_counter()
        status_code: int | None = None

        async def send_with_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                # A browser must not guess what a reply is, and nobody may keep a copy of it.
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("Cache-Control", "no-store")
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            logger.exception("unhandled_error", path=scope["path"])
            if status_code is not None:
                raise  # Part of the response was already sent, so it cannot be replaced.
            response = error_response(
                500, "INTERNAL_ERROR", "Something went wrong. Please try again.", request_id
            )
            await response(scope, receive, send_with_id)
        finally:
            if scope["path"] not in QUIET_PATHS:
                logger.info(
                    "request",
                    method=scope["method"],
                    path=scope["path"],  # Without the query string, which may hold private data.
                    status=status_code,
                    duration_ms=round((time.perf_counter() - started) * 1000, 1),
                )
