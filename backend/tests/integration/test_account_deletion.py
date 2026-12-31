"""Deleting an account must leave nothing of this student, and everything of all others."""

import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.core.database import get_engine
from tests.conftest import TEST_STORAGE
from tests.integration.conftest import PASSWORD, bearer, login, register
from tests.integration.test_chat import DEADLOCK, ChatStudent, FakeModel, model  # noqa: F401
from tests.integration.test_search import _process_all

pytestmark = pytest.mark.integration

URL = "/api/v1/auth/delete-account"


def _delete(client: TestClient, headers: dict[str, str], password: str = PASSWORD) -> Any:
    return client.post(URL, headers=headers, json={"password": password})


def _files() -> list[Path]:
    return [path for path in Path(TEST_STORAGE.name).rglob("*") if path.is_file()]


def _rows() -> dict[str, int]:
    """How many rows every table has. A new table is counted without a change here."""
    with get_engine().connect() as connection:
        tables = set(inspect(connection).get_table_names()) - {"alembic_version"}
        return {
            table: connection.scalar(text(f'SELECT count(*) FROM "{table}"')) or 0  # noqa: S608
            for table in tables
        }


ADD_STUDY_MATERIAL = """
WITH made AS (
    INSERT INTO study_materials (user_id, kind) VALUES (:user, 'notes') RETURNING id, user_id
), linked AS (
    INSERT INTO study_material_documents (material_id, document_id, user_id, position)
    SELECT made.id, documents.id, made.user_id, 0 FROM made
    JOIN documents ON documents.user_id = made.user_id
)
INSERT INTO study_items (material_id, step, position, section, content)
SELECT id, 0, 0, 0, '{}' FROM made
"""


def _student_with_everything(client: TestClient, session: Session, email: str) -> ChatStudent:
    student = ChatStudent(client, email)
    student.upload("os.pdf", [DEADLOCK])
    _process_all(session)
    student.chat_ok()
    user = client.get("/api/v1/users/me", headers=student.headers).json()["id"]
    session.execute(text(ADD_STUDY_MATERIAL), {"user": uuid.UUID(user)})
    session.commit()
    return student


def test_nothing_stays_and_other_students_keep_everything(
    client: TestClient,
    session: Session,
    model: FakeModel,  # noqa: F811
) -> None:
    ravi = _student_with_everything(client, session, "ravi@example.com")
    only_ravi, ravis_files = _rows(), _files()
    # Every table that belongs to a student is really used in this test.
    assert {name for name, rows in only_ravi.items() if rows == 0} == {
        "evaluation_runs",
        "evaluation_results",
    }
    asha = _student_with_everything(client, session, "asha@example.com")
    assert len(_files()) == 2

    deleted = _delete(client, asha.headers)
    assert (deleted.status_code, deleted.content) == (204, b"")
    assert _rows() == only_ravi
    assert _files() == ravis_files

    # The old token and the old password are worth nothing now.
    assert client.get("/api/v1/users/me", headers=asha.headers).status_code == 401
    assert client.post("/api/v1/auth/refresh").status_code == 401
    body = {"email": "asha@example.com", "password": PASSWORD}
    assert client.post("/api/v1/auth/login", json=body).status_code == 401
    assert ravi.chat_ok()["answer"]["answer_status"] == "answered"
    register(client, "asha@example.com")  # The address is free again.


def test_it_needs_the_right_password(client: TestClient) -> None:
    register(client)
    headers = bearer(login(client))
    wrong = _delete(client, headers, "not my password")
    assert (wrong.status_code, wrong.json()["error"]["code"]) == (403, "WRONG_PASSWORD")
    assert client.post(URL, headers=headers, json={}).status_code == 422
    assert client.post(URL, json={"password": PASSWORD}).status_code == 401
    assert client.get("/api/v1/users/me", headers=headers).status_code == 200


def test_the_password_cannot_be_guessed_forever(client: TestClient) -> None:
    register(client)
    headers = bearer(login(client))
    for _ in range(10):
        assert _delete(client, headers, "not my password").status_code == 403
    assert _delete(client, headers).status_code == 429
