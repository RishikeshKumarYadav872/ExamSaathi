import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.types import Message, Receive

from app.core.body_limit import SMALL_BODY_BYTES
from app.core.config import get_settings

UPLOAD = "/api/v1/documents/upload"
TOO_LARGE_UPLOAD = get_settings().max_upload_bytes + 1024 * 1024


@pytest.mark.parametrize(
    ("path", "size"), [("/api/v1/auth/login", SMALL_BODY_BYTES + 1), (UPLOAD, TOO_LARGE_UPLOAD)]
)
def test_large_request_is_refused_by_its_declared_size(
    client: TestClient, path: str, size: int
) -> None:
    response = client.post(path, content=b"x", headers={"Content-Length": str(size)})
    assert response.status_code == 413
    error = response.json()["error"]
    assert error["code"] == "REQUEST_TOO_LARGE"
    assert error["request_id"] == response.headers["X-Request-ID"]


async def _call(app: FastAPI, path: str, content_type: bytes, receive: Receive) -> int:
    """Call the app directly. The test client reads a whole body before sending it, so it
    cannot show how much of the body our app really asked for."""
    statuses = []

    async def send(message: Message) -> None:
        if message["type"] == "http.response.start":
            statuses.append(message["status"])

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"content-type", content_type)],
        "client": ("127.0.0.1", 1),
        "server": ("testserver", 80),
    }
    await app(scope, receive, send)
    assert len(statuses) == 1
    return int(statuses[0])


def test_large_request_without_a_declared_size_is_stopped_early(
    client: TestClient, app: FastAPI
) -> None:
    chunk = b" " * (256 * 1024)
    received = 0

    async def endless_body() -> Message:
        nonlocal received
        received += 1
        assert received < 100, "The app kept reading"
        return {"type": "http.request", "body": chunk, "more_body": True}

    assert client.portal is not None
    path = "/api/v1/auth/login"
    assert client.portal.call(_call, app, path, b"application/json", endless_body) == 413
    assert received == SMALL_BODY_BYTES // len(chunk) + 1


def test_strangers_cannot_make_us_read_their_file(client: TestClient, app: FastAPI) -> None:
    async def receive() -> Message:
        raise AssertionError("The body was read before the login was checked")

    assert client.portal is not None
    content_type = b"multipart/form-data; boundary=x"
    assert client.portal.call(_call, app, UPLOAD, content_type, receive) == 401
