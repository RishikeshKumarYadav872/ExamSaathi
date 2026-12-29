"""Creates a fresh test database, and empties it before every test."""

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.database import get_engine
from app.core.redis import get_redis
from tests.conftest import MAIN_DATABASE_URL, TEST_DATABASE_NAME, TEST_STORAGE

ALEMBIC = Config(str(Path(__file__).parents[2] / "alembic.ini"))
PASSWORD = "correct-horse-battery"


@pytest.fixture(scope="session", autouse=True)
def test_database() -> Iterator[None]:
    admin = create_engine(MAIN_DATABASE_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{TEST_DATABASE_NAME}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{TEST_DATABASE_NAME}"'))
    admin.dispose()
    command.upgrade(ALEMBIC, "head")
    yield
    get_engine().dispose()


@pytest.fixture(autouse=True)
def empty_services(test_database: None) -> None:
    with get_engine().begin() as connection:
        connection.execute(text("TRUNCATE users, evaluation_runs CASCADE"))
    get_redis().flushdb()
    for folder in Path(TEST_STORAGE.name).iterdir():
        shutil.rmtree(folder)


@pytest.fixture
def session() -> Iterator[Session]:
    with Session(get_engine(), expire_on_commit=False) as database_session:
        yield database_session


def register(client: TestClient, email: str = "asha@example.com") -> dict[str, object]:
    body = {"email": email, "password": PASSWORD, "full_name": "Asha Rao"}
    response = client.post("/api/v1/auth/register", json=body)
    assert response.status_code == 201, response.text
    result: dict[str, object] = response.json()
    return result


def login(client: TestClient, email: str = "asha@example.com") -> str:
    """Log in and return the access token. The client keeps the refresh cookie."""
    response = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return str(response.json()["access_token"])


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
