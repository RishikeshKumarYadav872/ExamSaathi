import pytest
from fastapi.testclient import TestClient

from app.api import health


def _ok() -> None:
    return None


def _broken() -> None:
    raise ConnectionError("could not reach db-host as user admin")


def test_health_works_without_database_or_redis(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_when_everything_works(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "check_database", _ok)
    monkeypatch.setattr(health, "check_redis", _ok)
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok", "redis": "ok"}}


@pytest.mark.parametrize("broken", ["database", "redis"])
def test_not_ready_when_one_dependency_fails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, broken: str
) -> None:
    for name in ("database", "redis"):
        monkeypatch.setattr(health, f"check_{name}", _broken if name == broken else _ok)
    response = client.get("/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert [name for name, result in body["checks"].items() if result == "error"] == [broken]
    assert "admin" not in response.text


def test_not_ready_with_real_clients_and_closed_ports(client: TestClient) -> None:
    """Uses the real drivers against a closed port, so nothing is mocked here."""
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["checks"] == {"database": "error", "redis": "error"}
