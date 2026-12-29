import json
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from app.core.errors import AppError


class LoginBody(BaseModel):
    email: str
    password: int


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("secret database detail")

    @app.get("/expected")
    def expected() -> None:
        raise AppError("DOCUMENT_TOO_LARGE", "The file is too large.", 413)

    @app.post("/login")
    def login(body: LoginBody) -> None:
        return None

    return TestClient(app)


def test_an_answer_that_breaks_off_is_not_called_complete(app: FastAPI) -> None:
    """The first part is already sent, so a neat error reply is no longer possible."""

    @app.get("/broken")
    def broken() -> StreamingResponse:
        def parts() -> Iterator[bytes]:
            yield b"first part"
            raise RuntimeError("secret database detail")

        return StreamingResponse(parts())

    # The server then cuts the connection, and the page says that it was lost.
    with pytest.raises(RuntimeError):
        TestClient(app).get("/broken")


def test_unknown_url_uses_our_error_shape(client: TestClient) -> None:
    response = client.get("/nope")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "NOT_FOUND"
    assert error["request_id"] == response.headers["X-Request-ID"]


def test_wrong_method_keeps_the_allow_header(client: TestClient) -> None:
    response = client.post("/health")
    assert response.status_code == 405
    assert "GET" in response.headers["Allow"]


def test_expected_error(client: TestClient) -> None:
    response = client.get("/expected")
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "DOCUMENT_TOO_LARGE"
    assert response.json()["error"]["message"] == "The file is too large."


def test_validation_error_names_the_field_but_not_the_value(client: TestClient) -> None:
    response = client.post("/login", json={"email": "a@b.c", "password": "hunter2"})
    assert response.status_code == 422
    assert "body.password" in response.json()["error"]["message"]
    assert "hunter2" not in response.text


def test_crash_is_hidden_from_the_user_but_logged(
    client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    response = client.get("/boom")
    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "INTERNAL_ERROR"
    assert "secret" not in json.dumps(response.json())
    logs = capsys.readouterr().out
    assert "secret database detail" in logs
    assert error["request_id"] in logs


@pytest.mark.parametrize(
    "problem",
    [
        OperationalError("SELECT 1", {}, Exception("could not reach db-host as user admin")),
        PoolTimeout("QueuePool limit of size 20 reached for db-host"),
    ],
)
def test_a_busy_database_is_not_called_a_bug(
    app: FastAPI, capsys: pytest.CaptureFixture[str], problem: Exception
) -> None:
    @app.get("/busy")
    def busy() -> None:
        raise problem

    response = TestClient(app).get("/busy")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert response.headers["Retry-After"] == "5"
    assert "db-host" not in response.text
    logs = capsys.readouterr().out
    assert "database_unavailable" in logs
    assert "db-host" not in logs


@pytest.mark.parametrize("path", ["/health", "/nope", "/boom", "/expected"])
def test_every_reply_tells_browsers_to_be_careful(client: TestClient, path: str) -> None:
    headers = client.get(path).headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Cache-Control"] == "no-store"


def test_every_request_gets_its_own_id(client: TestClient) -> None:
    first = client.get("/health", headers={"X-Request-ID": "attacker-value"})
    second = client.get("/health")
    assert first.headers["X-Request-ID"] != "attacker-value"
    assert first.headers["X-Request-ID"] != second.headers["X-Request-ID"]
