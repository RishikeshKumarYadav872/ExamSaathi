"""PostgreSQL itself keeps students apart, even if one of our queries forgets to (docs/05, 5.2).

So the queries here are wrong on purpose: they never ask for one student.
"""

import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, SessionDep
from app.core import database
from app.core.config import get_settings
from app.core.database import act_as, get_engine
from app.main import create_app
from app.models import Base, Document, User
from tests.integration.conftest import bearer, login, register

pytestmark = pytest.mark.integration

TABLES = sorted(Base.metadata.tables)
SHARED = {"evaluation_runs", "evaluation_results"}

# One row in every table, all of the same student.
EVERYTHING = """
WITH u AS (
    INSERT INTO users (email, password_hash, full_name) VALUES (:name, 'x', :name) RETURNING id
), token AS (
    INSERT INTO refresh_tokens (user_id, token_hash, family_id, expires_at)
    SELECT id, :name, gen_random_uuid(), now() + interval '1 day' FROM u
), d AS (
    INSERT INTO documents
        (user_id, display_name, storage_key, sha256, size_bytes, mime_type, page_count, status)
    SELECT id, :name, :name, repeat('a', 64), 1, 'application/pdf', 1, 'completed' FROM u
    RETURNING id, user_id
), chunk AS (
    INSERT INTO document_chunks
        (document_id, user_id, page_number, chunk_index, content, token_count, embedding,
         embedding_model, words)
    SELECT id, user_id, 1, 0, :name, 5, array_fill(0.1, ARRAY[384])::vector, 'any', '{}' FROM d
), job AS (
    INSERT INTO processing_jobs (document_id, status) SELECT id, 'completed' FROM d
), chat AS (
    INSERT INTO conversations (user_id, title) SELECT id, :name FROM u RETURNING id
), answer AS (
    INSERT INTO messages (conversation_id, position, role, content, answer_status, source_type)
    SELECT id, 1, 'assistant', :name, 'answered', 'documents' FROM chat RETURNING id
), citation AS (
    INSERT INTO message_citations
        (message_id, position, source_type, document_id, document_name, page_number)
    SELECT answer.id, 1, 'documents', d.id, :name, 1 FROM answer, d
), material AS (
    INSERT INTO study_materials (user_id, kind) SELECT id, 'notes' FROM u RETURNING id, user_id
), link AS (
    INSERT INTO study_material_documents (material_id, document_id, user_id, position)
    SELECT material.id, d.id, d.user_id, 0 FROM material, d
), item AS (
    INSERT INTO study_items (material_id, step, position, section, content)
    SELECT id, 0, 0, 0, '{}' FROM material
)
SELECT id FROM u
"""
RUN = """
WITH run AS (
    INSERT INTO evaluation_runs (kind, settings, git_commit, steps_total)
    VALUES ('search', '{}', 'abc', 1) RETURNING id
)
INSERT INTO evaluation_results (run_id, question_id, scores) SELECT id, 'q', '{}' FROM run
"""


@pytest.fixture
def students(session: Session) -> tuple[uuid.UUID, uuid.UUID]:
    first, second = (
        session.execute(text(EVERYTHING), {"name": name}).scalar_one() for name in ("a", "b")
    )
    session.execute(text(RUN))
    session.commit()
    return first, second


@pytest.fixture
def limited(students: tuple[uuid.UUID, uuid.UUID]) -> Iterator[Session]:
    """What the first student's requests can do."""
    with Session(get_engine(), expire_on_commit=False) as own_session:
        act_as(own_session, students[0])
        yield own_session


def _count(session: Session, table: str) -> int:
    return session.scalar(text(f"SELECT count(*) FROM {table}")) or 0  # noqa: S608


def test_every_table_has_a_rule(session: Session) -> None:
    """Fails if a later phase adds a table and forgets this."""
    query = "SELECT relname FROM pg_class WHERE relrowsecurity"
    assert sorted(session.scalars(text(query))) == TABLES


@pytest.mark.parametrize("table", TABLES)
def test_a_query_without_a_filter_shows_only_my_rows(
    session: Session, limited: Session, table: str
) -> None:
    everything = 1 if table in SHARED else 2
    assert _count(session, table) == everything  # The workers see all.
    assert _count(limited, table) == everything - 1


@pytest.mark.parametrize("table", TABLES)
def test_an_unknown_student_sees_nothing(
    students: tuple[uuid.UUID, uuid.UUID], session: Session, table: str
) -> None:
    act_as(session, uuid.uuid4())
    assert _count(session, table) == 0
    session.rollback()
    session.info.clear()
    session.execute(text("SET LOCAL ROLE examsaathi_student"))  # The code forgot to say who.
    assert _count(session, table) == 0


@pytest.mark.parametrize("table", sorted(SHARED))
def test_admins_see_the_measurements_but_no_student_data(
    students: tuple[uuid.UUID, uuid.UUID], session: Session, limited: Session, table: str
) -> None:
    session.execute(text("UPDATE users SET role = 'admin' WHERE full_name = 'a'"))
    session.commit()
    assert _count(limited, table) == 1
    assert _count(limited, "documents") == 1


@pytest.mark.parametrize(
    ("table", "change"),
    [
        ("users", "full_name = 'stolen'"),
        ("refresh_tokens", "revoked_at = now()"),
        ("documents", "display_name = 'stolen'"),
        ("processing_jobs", "attempts = 5"),
        ("conversations", "title = 'stolen'"),
        ("message_citations", "excerpt = 'stolen'"),
        ("study_materials", "attempts = 5"),
    ],
)
def test_a_change_without_a_filter_changes_only_my_rows(
    limited: Session, table: str, change: str
) -> None:
    result = limited.execute(text(f"UPDATE {table} SET {change}"))  # noqa: S608
    assert result.rowcount == 1  # type: ignore[attr-defined]


@pytest.mark.parametrize("table", ["documents", "conversations", "study_materials"])
def test_deleting_everything_deletes_only_mine(
    session: Session, limited: Session, table: str
) -> None:
    limited.execute(text("DELETE FROM study_materials"))  # Documents need this first.
    limited.execute(text(f"DELETE FROM {table}"))  # noqa: S608
    limited.commit()
    assert _count(session, table) == 1


def test_nothing_can_be_given_to_or_taken_from_somebody_else(
    students: tuple[uuid.UUID, uuid.UUID], limited: Session
) -> None:
    for statement in (
        "INSERT INTO conversations (user_id, title) VALUES (:other, 'planted')",
        "UPDATE conversations SET user_id = :other",
    ):
        with pytest.raises(ProgrammingError, match="row-level security"):
            limited.execute(text(statement), {"other": students[1]})
        limited.rollback()


def test_a_message_cannot_be_put_into_somebody_elses_chat(
    session: Session, limited: Session
) -> None:
    other = session.scalar(text("SELECT id FROM conversations WHERE title = 'b'"))
    statement = (
        "INSERT INTO messages (conversation_id, position, role, content, mode)"
        " VALUES (:chat, 2, 'user', 'planted', 'document_only')"
    )
    with pytest.raises(ProgrammingError, match="row-level security"):
        limited.execute(text(statement), {"chat": other})


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE users SET role = 'admin'",
        "UPDATE users SET is_active = true",
        "UPDATE users SET email = 'other@example.com'",
        "INSERT INTO users (email, password_hash, full_name) VALUES ('c', 'x', 'c')",
        "DELETE FROM users",
        "DELETE FROM refresh_tokens",
        "UPDATE document_chunks SET content = 'planted'",
        "UPDATE messages SET content = 'planted'",
        "UPDATE study_items SET step = 1",
        "UPDATE evaluation_results SET scores = '{}'",
        "TRUNCATE documents CASCADE",
        "DROP TABLE documents",
        "ALTER TABLE documents DISABLE ROW LEVEL SECURITY",
        "SELECT * FROM alembic_version",
    ],
)
def test_requests_have_no_right_to_do_more_than_they_need(limited: Session, statement: str) -> None:
    with pytest.raises(ProgrammingError, match=r"permission denied|must be owner"):
        limited.execute(text(statement))


def test_the_limit_stays_for_the_whole_request_and_ends_with_it(
    limited: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    role = text("SELECT current_user, current_setting('app.student_id', true)")
    me = limited.info["student_id"]
    for end in (limited.commit, limited.rollback):
        assert tuple(limited.execute(role).one()) == ("examsaathi_student", me)
        end()
    # The next user of the same connection must not inherit anything.
    limited.execute(role)
    connection = limited.connection()
    limited.commit()
    with connection.engine.connect() as next_one:
        user, student = next_one.execute(role).one()
    assert user != "examsaathi_student"
    assert not student


def test_a_limit_that_starts_in_the_middle_of_a_transaction_works_too(
    students: tuple[uuid.UUID, uuid.UUID], session: Session
) -> None:
    assert _count(session, "documents") == 2
    act_as(session, students[1])
    assert _count(session, "documents") == 1


def test_real_requests_run_with_the_limit(
    students: tuple[uuid.UUID, uuid.UUID], app: FastAPI
) -> None:
    @app.get("/forgotten-filter")
    def everything(user: CurrentUser, session: SessionDep) -> list[int]:
        def count() -> int:
            return session.scalar(select(func.count()).select_from(Document)) or 0

        before = count()
        session.commit()
        return [before, count(), session.scalar(select(func.count()).select_from(User)) or 0]

    client = TestClient(app)
    register(client)
    reply = client.get("/forgotten-filter", headers=bearer(login(client)))
    assert reply.json() == [0, 0, 1]


# --- Not only privacy: nobody may block the others ---


def test_a_broken_query_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    with get_engine().connect() as connection:
        connection.invalidate()  # A new connection, whose first transaction is undone.
        connection.rollback()
        connection.execute(text("SELECT 1"))
        connection.rollback()
        names = ("statement_timeout", "lock_timeout", "idle_in_transaction_session_timeout")
        limits = [connection.scalar(text(f"SHOW {name}")) for name in names]
        assert limits == ["30s", "10s", "1min"]
        connection.execute(text("SET LOCAL statement_timeout = '50ms'"))
        with pytest.raises(DBAPIError, match="statement timeout"):
            connection.execute(text("SELECT pg_sleep(5)"))


def test_many_requests_with_few_connections_do_not_wait_for_each_other_forever(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A request that keeps its connection while it waits for a thread blocks all threads that
    wait for a connection."""
    monkeypatch.setattr(get_settings(), "request_threads", 10)
    small = create_engine(
        get_settings().database_url.get_secret_value(),
        pool_size=2,
        max_overflow=0,
        pool_timeout=5,
    )
    with TestClient(create_app()) as client:
        register(client)
        headers = bearer(login(client))
        monkeypatch.setattr(database, "get_engine", lambda: small)

        def ask(_: int) -> int:
            return client.get("/api/v1/documents", headers=headers).status_code

        with ThreadPoolExecutor(60) as pool:
            assert set(pool.map(ask, range(240))) == {200}
    small.dispose()
