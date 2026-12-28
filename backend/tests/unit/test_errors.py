import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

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


def test_every_request_gets_its_own_id(client: TestClient) -> None:
    first = client.get("/health", headers={"X-Request-ID": "attacker-value"})
    second = client.get("/health")
    assert first.headers["X-Request-ID"] != "attacker-value"
    assert first.headers["X-Request-ID"] != second.headers["X-Request-ID"]
