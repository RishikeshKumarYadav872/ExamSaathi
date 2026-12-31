"""Sends progress while an answer is written, as Server-Sent Events (SSE).

A client asks for this with the header `Accept: text/event-stream`. All others get one normal
JSON reply. The events are:

    status  {"stage": "searching", "reading": []}   what happens now
    done    the same JSON as the normal reply       always the last event
    error   {"error": {"code": ..., ...}}           the same shape as every other error

There are no events with unchecked text. A student must never see a statement that is taken
back later, and the check needs the whole answer.
"""

import json
from collections.abc import Generator
from typing import Any

import anyio
import structlog
from fastapi import Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from starlette.types import Receive, Scope, Send

from app.core.errors import AppError, error_body
from app.services.steps import Step, Steps, run

logger = structlog.get_logger()

EVENT_STREAM = "text/event-stream"
HEADERS = {
    # "no-transform": a server in between would compress the reply, and hold it back for that.
    "Cache-Control": "no-store, no-transform",
    "X-Accel-Buffering": "no",
}


class EventStream(StreamingResponse):
    """Ends the work as soon as the reply ends, also if the browser went away."""

    def __init__(self, events: Generator[str], steps: Steps[Any]) -> None:
        super().__init__(events, media_type=EVENT_STREAM, headers=HEADERS)
        self._steps = steps

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            # Python would close them too, but only when its garbage collector runs. After a
            # disconnect this task is cancelled, so the last part needs protection.
            with anyio.CancelScope(shield=True):
                await run_in_threadpool(self._steps.close)


def reply[T: BaseModel](request: Request, steps: Steps[T]) -> T | StreamingResponse:
    if EVENT_STREAM not in request.headers.get("accept", ""):
        return run(steps)
    # The first step runs before we start to reply. All checks are in it, so a wrong request
    # still gets a normal error with the right status code.
    try:
        first = next(steps)
    except StopIteration as done:  # Nothing to wait for.
        result: T = done.value
        return result
    request_id: str = request.state.request_id
    return EventStream(_events(first, steps, request_id), steps)


def _events[T: BaseModel](first: Step, steps: Steps[T], request_id: str) -> Generator[str]:
    """If the browser disconnects, the server stops asking for events, and so the work ends."""
    step = first
    try:
        while True:
            yield _event("status", json.dumps(step._asdict()))
            try:
                step = next(steps)
            except StopIteration as done:
                yield _event("done", done.value.model_dump_json())
                return
    except AppError as exc:
        yield _event(
            "error", json.dumps(error_body(exc.code, exc.message, request_id, exc.details))
        )
    except Exception:
        # The reply has already started, so the usual handler cannot replace it.
        logger.exception("stream_failed")
        message = "Something went wrong. Please try again."
        yield _event("error", json.dumps(error_body("INTERNAL_ERROR", message, request_id)))


def _event(name: str, data: str) -> str:
    # JSON has no line breaks here, so one "data" line is always enough.
    return f"event: {name}\ndata: {data}\n\n"
