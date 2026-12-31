"""Progress events, and what happens when the browser goes away."""

import asyncio
import gc
import json
import time
from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from pydantic import BaseModel
from structlog.testing import capture_logs

from app.api.streaming import reply
from app.core.errors import AppError, register_error_handlers
from app.core.middleware import RequestContextMiddleware
from app.services.steps import Step, Steps, run

STREAM = {"Accept": "text/event-stream"}


class Result(BaseModel):
    text: str = "Line one.\nLine “two”. हिन्दी"


def _good() -> Steps[Result]:
    yield Step("searching")
    yield Step("writing", ("a.pdf", "b.pdf"))
    return Result()


def _app(work: Callable[[], Steps[Result]]) -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestContextMiddleware)

    @app.post("/work", response_model=Result)
    def endpoint(request: Request) -> Result | StreamingResponse:
        return reply(request, work())

    return app


def _events(text: str) -> list[tuple[str, Any]]:
    assert text.endswith("\n\n")
    events = []
    for block in text[:-2].split("\n\n"):
        event, data = block.split("\n")  # Exactly two lines.
        events.append((event.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


def test_progress_and_then_the_result() -> None:
    response = TestClient(_app(_good)).post("/work", headers=STREAM)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    # Without "no-transform", the page's server compresses the stream and holds it back.
    assert response.headers["cache-control"] == "no-store, no-transform"
    assert _events(response.text) == [
        ("status", {"stage": "searching", "reading": []}),
        ("status", {"stage": "writing", "reading": ["a.pdf", "b.pdf"]}),
        ("done", {"text": Result().text}),
    ]


def test_without_the_header_there_is_one_normal_reply() -> None:
    response = TestClient(_app(_good)).post("/work")
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"text": Result().text}


def test_work_without_steps_gets_a_normal_reply() -> None:
    def work() -> Steps[Result]:
        return Result()
        yield

    response = TestClient(_app(work)).post("/work", headers=STREAM)
    assert response.json() == {"text": Result().text}


def test_a_mistake_before_the_first_step_is_a_normal_error() -> None:
    def work() -> Steps[Result]:
        raise AppError("NO_DOCUMENTS", "Upload a document first.", 409)
        yield

    app = _app(work)
    register_error_handlers(app)
    response = TestClient(app).post("/work", headers=STREAM)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NO_DOCUMENTS"


@pytest.mark.parametrize(
    ("problem", "code", "message"),
    [
        (AppError("CONVERSATION_FULL", "This chat is full.", 409), "CONVERSATION_FULL", "This ch"),
        (AppError("LATER", "Later.", 503, details={"retry_at": "13:30"}), "LATER", "Later."),
        (ValueError("secret detail"), "INTERNAL_ERROR", "Something went wrong"),
    ],
)
def test_a_later_mistake_is_the_last_event(problem: Exception, code: str, message: str) -> None:
    def work() -> Steps[Result]:
        yield Step("searching")
        raise problem

    with capture_logs() as logs:
        response = TestClient(_app(work)).post("/work", headers=STREAM)
    [_, (name, data)] = _events(response.text)
    assert name == "error"
    assert data["error"]["code"] == code
    assert data["error"]["message"].startswith(message)
    assert data["error"]["request_id"] == response.headers["x-request-id"]
    assert "secret" not in response.text
    assert data["error"].get("details") == getattr(problem, "details", None)
    # An unexpected error must be findable in the log.
    assert any(log["event"] == "stream_failed" for log in logs) is (code == "INTERNAL_ERROR")


@pytest.mark.parametrize("busy", [False, True], ids=["while sending", "while working"])
def test_no_more_work_after_the_browser_is_gone(busy: bool) -> None:
    log: list[str] = []
    loop: asyncio.AbstractEventLoop
    gone: asyncio.Event

    def work() -> Steps[Result]:
        try:
            for number in range(5):
                log.append(f"work {number}")
                if busy and number == 1:  # Like a call to Gemini, which cannot be stopped.
                    loop.call_soon_threadsafe(gone.set)
                    time.sleep(0.3)
                yield Step("writing")
        except GeneratorExit:
            log.append("stopped")
            raise
        return Result()

    async def visit() -> None:
        nonlocal loop, gone
        loop, gone = asyncio.get_running_loop(), asyncio.Event()

        async def receive() -> dict[str, Any]:
            if not log:
                return {"type": "http.request", "body": b"", "more_body": False}
            await gone.wait()
            return {"type": "http.disconnect"}

        async def send(message: Any) -> None:
            if not busy and b"status" in message.get("body", b"") and len(log) == 2:
                gone.set()
                await asyncio.sleep(5)  # Cancelled at once if the server notices.

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},  # The same as uvicorn.
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/work",
            "raw_path": b"/work",
            "query_string": b"",
            "root_path": "",
            "headers": [(b"accept", b"text/event-stream")],
            "server": ("test", 80),
            "client": ("test", 1),
        }
        await asyncio.wait_for(_app(work)(scope, receive, send), timeout=4)

    # Python's garbage collector also ends unfinished work, but only at some later time. Then
    # nobody knows for minutes what the stopped question has cost.
    gc.disable()
    try:
        asyncio.run(visit())
    finally:
        gc.enable()
    assert log == ["work 0", "work 1", "stopped"]


def test_run_ignores_the_progress() -> None:
    assert run(_good()) == Result()
