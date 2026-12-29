"""The hourly cleaning, and the lines in the log about waiting work."""

import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from structlog.testing import capture_logs

from app.models import Document, ProcessingJob, RefreshToken
from app.providers.storage import get_storage, new_storage_key
from app.services import cleaning, monitoring
from app.worker import tasks
from tests.conftest import TEST_STORAGE
from tests.integration.conftest import bearer, login, register
from tests.pdf_files import make_pdf

pytestmark = pytest.mark.integration


def _age(days: float) -> None:
    """Make all files older."""
    moment = (datetime.now(UTC) - timedelta(days=days)).timestamp()
    for path in _files():
        os.utime(path, (moment, moment))


def _files() -> list[Path]:
    return [path for path in Path(TEST_STORAGE.name).rglob("*") if path.is_file()]


def _upload(client: TestClient, email: str = "asha@example.com") -> None:
    register(client, email)
    files = {"file": ("a.pdf", make_pdf(["Text"]), "application/pdf")}
    headers = bearer(login(client, email))
    assert client.post("/api/v1/documents/upload", headers=headers, files=files).status_code == 202


def _lost_files(count: int, tmp_path: Path) -> None:
    source = tmp_path / "lost"
    source.write_bytes(b"lost")
    for _ in range(count):
        get_storage().save(new_storage_key(uuid.uuid4()), source)


def test_only_files_without_a_document_are_deleted(
    client: TestClient, session: Session, tmp_path: Path
) -> None:
    _upload(client)
    _lost_files(3, tmp_path)
    assert cleaning.remove_unused_files() == 0  # They could belong to an upload right now.
    assert len(_files()) == 4
    _age(days=2)
    _lost_files(1, tmp_path)
    assert cleaning.remove_unused_files() == 3
    key = session.scalar(select(Document.storage_key))
    assert key
    assert get_storage().get_path(key).is_file()
    assert len(_files()) == 2


def test_no_document_loses_its_file_when_there_are_many(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The files are looked up in several queries. All results count, not only the last."""
    monkeypatch.setattr(cleaning, "BATCH", 1)
    for name in ("a", "b", "c"):
        _upload(client, f"{name}@example.com")
    kept = set(_files())
    _lost_files(1, tmp_path)
    _age(days=2)
    tasks.clean_up()  # What the timer runs every hour.
    assert set(_files()) == kept


def test_nothing_is_deleted_if_too_much_looks_unused(client: TestClient, tmp_path: Path) -> None:
    """For example with an old copy of the database. Then these may be the only copies."""
    _upload(client)
    _lost_files(cleaning.ALWAYS_NORMAL + 1, tmp_path)
    _age(days=2)
    with capture_logs() as logs:
        assert cleaning.remove_unused_files() == 0
    assert [entry["event"] for entry in logs] == ["too_many_unused_files"]
    assert len(_files()) == cleaning.ALWAYS_NORMAL + 2


def test_expired_logins_of_everybody_are_deleted(client: TestClient, session: Session) -> None:
    for email in ("a@example.com", "b@example.com", "c@example.com"):
        register(client, email)
        login(client, email)
    tokens = session.scalars(select(RefreshToken.id)).all()
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.id.in_(tokens[:2]))
        .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    session.commit()
    tasks.clean_up()
    assert session.scalar(select(func.count()).select_from(RefreshToken)) == 1


def test_the_log_shows_how_long_work_is_waiting(client: TestClient, session: Session) -> None:
    with capture_logs() as logs:
        monitoring.log_queues()
    assert logs == []
    _upload(client)
    session.execute(
        update(ProcessingJob).values(created_at=datetime.now(UTC) - timedelta(minutes=5))
    )
    session.commit()
    with capture_logs() as logs:
        tasks.requeue_overdue()  # What the timer runs every minute.
    lines = [entry for entry in logs if entry["event"] == "queue_status"]
    assert [(line["queue"], line["pending"]) for line in lines] == [("documents", 1)]
    assert 300 <= lines[0]["oldest_seconds"] < 330
    session.execute(update(ProcessingJob).values(status="completed"))
    session.commit()
    with capture_logs() as logs:
        monitoring.log_queues()
    assert logs == []
