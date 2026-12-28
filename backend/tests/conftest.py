"""Shared test setup. The environment is prepared before any app module is imported."""

import os
import tempfile
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import make_url

# Without real addresses, use port 1. It is never open, so a unit test that touches a
# real service by mistake fails at once.
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://user:s3cret-pw@127.0.0.1:1/unit")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:1/0")
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET"] = "test-secret-that-is-long-enough-1234567890"

# Integration tests delete data. They must never do that in the database you work with,
# so all tests use a separate database ("..._test") and a separate Redis area (15).
MAIN_DATABASE_URL = make_url(os.environ["DATABASE_URL"])
TEST_DATABASE_NAME = f"{MAIN_DATABASE_URL.database}_test"
os.environ["DATABASE_URL"] = MAIN_DATABASE_URL.set(database=TEST_DATABASE_NAME).render_as_string(
    hide_password=False
)
os.environ["REDIS_URL"] = os.environ["REDIS_URL"].rsplit("/", 1)[0] + "/15"

# Uploaded files also go to a temporary folder, which Python deletes at the end.
TEST_STORAGE = tempfile.TemporaryDirectory(prefix="examsaathi-tests-")
os.environ["STORAGE_DIR"] = TEST_STORAGE.name

from app.main import create_app  # noqa: E402


@pytest.fixture
def app() -> FastAPI:
    return create_app()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
