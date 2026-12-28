"""Auth behaviour that must work before the database is even contacted."""

import pytest
from fastapi.testclient import TestClient

REGISTER = {"email": "asha@example.com", "password": "long-enough-pw", "full_name": "Asha"}


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer nope"}, {"Authorization": "x"}])
def test_profile_needs_a_valid_token(client: TestClient, headers: dict[str, str]) -> None:
    response = client.get("/api/v1/users/me", headers=headers)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == "NOT_AUTHENTICATED"


@pytest.mark.parametrize("path", ["refresh", "logout"])
@pytest.mark.parametrize("origin", ["https://evil.example", "null", "http://localhost:3000.evil"])
def test_other_websites_cannot_use_the_cookie(client: TestClient, path: str, origin: str) -> None:
    response = client.post(f"/api/v1/auth/{path}", headers={"Origin": origin})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ORIGIN_NOT_ALLOWED"


@pytest.mark.parametrize("origin", [None, "http://localhost:3000", "http://testserver"])
def test_our_own_pages_can_log_out(client: TestClient, origin: str | None) -> None:
    headers = {"Origin": origin} if origin else {}
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"password": "short"}, "password"),
        ({"password": "x" * 129}, "password"),
        ({"email": "not-an-email"}, "email"),
        ({"full_name": "   "}, "full_name"),
        ({"full_name": "null\u0000byte"}, "full_name"),
        ({"role": "admin"}, "role"),
    ],
)
def test_bad_registration_is_rejected(
    client: TestClient, change: dict[str, str], field: str
) -> None:
    response = client.post("/api/v1/auth/register", json=REGISTER | change)
    assert response.status_code == 422
    assert field in response.json()["error"]["message"]


def test_login_is_refused_when_attempts_cannot_be_counted(client: TestClient) -> None:
    """Redis is down here. Allowing the login would mean unlimited password guesses."""
    body = {"email": "asha@example.com", "password": "long-enough-pw"}
    response = client.post("/api/v1/auth/login", json=body)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
