"""Processing with real PostgreSQL, Redis, files and PDFs.

The tests call the same function as the worker, so they can stop it at exact moments. CI
also runs a real worker in Docker.
"""

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from structlog.testing import capture_logs

from app.core.redis import get_redis
from app.ingestion import pdf_reader
from app.ingestion.failures import UnusableDocument
from app.ingestion.types import Chunk
from app.models import Document, DocumentChunk, ProcessingJob
from app.providers import embeddings
from app.repositories import chunks as chunks_repository
from app.services import jobs, processing
from app.worker import queue
from tests.integration.conftest import ALEMBIC, bearer, login, register
from tests.pdf_files import make_pdf

pytestmark = pytest.mark.integration

URL = "/api/v1/documents"
STUDENT_TEXT = "private notes of a student"
PAGES = [
    "Normalization reduces redundancy in tables.",
    "",
    "A trans-\naction is atomic, consistent, isolated and durable.",
]
# 40 lines fit on a page. Text below the page edge is ignored, as it should be.
LONG_PDF = make_pdf(
    ["\n".join(f"Line {n} on page {p} explains joins." for n in range(40)) for p in range(3)]
)


class Student:
    """A logged-in student with one uploaded document."""

    def __init__(self, client: TestClient, content: bytes, email: str = "asha@example.com") -> None:
        register(client, email)
        self.client = client
        self.headers = bearer(login(client, email))
        files = {"file": ("notes.pdf", content, "application/pdf")}
        response = client.post(f"{URL}/upload", headers=self.headers, files=files)
        assert response.status_code == 202, response.text
        self.document_id = response.json()["id"]

    def get(self) -> Any:
        return self.client.get(f"{URL}/{self.document_id}", headers=self.headers).json()

    def chunks(self, query: str = "") -> Any:
        url = f"{URL}/{self.document_id}/chunks{query}"
        return self.client.get(url, headers=self.headers).json()

    def retry(self) -> Any:
        return self.client.post(f"{URL}/{self.document_id}/retry", headers=self.headers)

    def delete(self) -> None:
        url = f"{URL}/{self.document_id}"
        assert self.client.delete(url, headers=self.headers).status_code == 204


def _job(session: Session) -> ProcessingJob:
    """The newest job, as it is in the database now."""
    session.rollback()
    query = select(ProcessingJob).order_by(ProcessingJob.created_at.desc()).limit(1)
    return session.scalars(query.execution_options(populate_existing=True)).one()


def _queue_length() -> int:
    return int(get_redis().llen("celery"))


def _count_chunks(session: Session) -> int:
    session.rollback()
    return session.scalar(select(func.count()).select_from(DocumentChunk)) or 0


def _break_once(monkeypatch: pytest.MonkeyPatch, times: int = 1) -> None:
    """Make extraction fail like a temporary problem, then work normally."""
    real = pdf_reader.extract_pages
    calls = 0

    def flaky(path: Path) -> list[str]:
        nonlocal calls
        calls += 1
        if calls <= times:
            raise OSError(STUDENT_TEXT)
        return real(path)

    monkeypatch.setattr(pdf_reader, "extract_pages", flaky)


# --- The normal way ---


def test_upload_to_chunks_with_correct_pages(client: TestClient, session: Session) -> None:
    student = Student(client, make_pdf(PAGES))
    assert student.get()["status"] == "pending"
    assert student.chunks() == {"items": [], "total": 0}
    assert _queue_length() == 1

    processing.process(_job(session).id)

    document = student.get()
    assert document["status"] == "completed"
    assert (document["page_count"], document["pages_with_text"]) == (3, 2)
    assert document["error_code"] is document["error_message"] is None
    items = student.chunks()["items"]
    assert [(c["page_number"], c["chunk_index"], c["content"]) for c in items] == [
        (1, 0, PAGES[0]),
        (3, 1, "A transaction is atomic, consistent, isolated and durable."),
    ]
    job = _job(session)
    assert (job.status, job.attempts, job.error_code) == ("completed", 1, None)
    assert job.started_at and job.finished_at and job.started_at < job.finished_at


def test_chunks_are_paged_in_order(client: TestClient, session: Session) -> None:
    student = Student(client, LONG_PDF)
    processing.process(_job(session).id)
    everything = student.chunks("?limit=100")
    assert everything["total"] == len(everything["items"]) > 2
    second = student.chunks("?limit=1&offset=1")
    assert second["items"] == everything["items"][1:2]
    assert second["total"] == everything["total"]


# --- PDFs we cannot use ---


@pytest.mark.parametrize(
    "pages", [["", "", ""], ["Scanned App 1", "Scanned App 2"]], ids=["pictures", "only-stamps"]
)
def test_scanned_pdf_fails_with_a_helpful_message(
    client: TestClient, session: Session, pages: list[str]
) -> None:
    student = Student(client, make_pdf(pages))
    processing.process(_job(session).id)
    document = student.get()
    assert (document["status"], document["error_code"]) == ("failed", "NO_TEXT_FOUND")
    assert "scanned" in document["error_message"]
    job = _job(session)
    assert (job.status, job.attempts) == ("failed", 1)  # Trying again would not help.
    assert jobs.requeue_overdue() == 0


def test_only_a_failed_document_can_be_retried(client: TestClient, session: Session) -> None:
    student = Student(client, make_pdf([""]))
    assert student.retry().status_code == 409
    first = _job(session).id
    processing.process(first)

    response = student.retry()
    assert response.status_code == 202
    assert (response.json()["status"], response.json()["error_code"]) == ("pending", None)
    assert _job(session).id != first
    assert _queue_length() == 2
    assert student.retry().status_code == 409  # Already waiting.


def test_two_retry_clicks_create_one_job(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    student = Student(client, make_pdf([""]))
    processing.process(_job(session).id)
    real_create = jobs.create

    def slow_create(*args: Any) -> ProcessingJob:
        time.sleep(0.3)  # Time for the other clicks to pass the check too, without the lock.
        return real_create(*args)

    monkeypatch.setattr(jobs, "create", slow_create)
    with ThreadPoolExecutor(4) as pool:
        codes = sorted(pool.map(lambda _: student.retry().status_code, range(4)))
    assert codes == [202, 409, 409, 409]


# --- Problems that go away ---


def test_temporary_error_is_retried(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    student = Student(client, make_pdf(PAGES))
    _break_once(monkeypatch)
    with capture_logs() as logs:
        processing.process(_job(session).id)
    assert STUDENT_TEXT not in str(logs)
    assert any(line["event"] == "processing_error" for line in logs)

    job = _job(session)
    assert (job.status, job.attempts) == ("pending", 1)
    assert timedelta(0) < job.next_check_at - datetime.now(UTC) <= timedelta(minutes=1)
    assert student.get()["status"] == "pending"

    processing.process(job.id)
    assert student.get()["status"] == "completed"
    assert _job(session).attempts == 2


def test_we_give_up_after_three_attempts(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    student = Student(client, make_pdf(PAGES))
    _break_once(monkeypatch, times=3)
    for _ in range(3):
        processing.process(_job(session).id)
    assert (_job(session).status, _job(session).attempts) == ("failed", 3)
    assert student.get()["error_code"] == "PROCESSING_FAILED"
    # The student can still ask for a new try.
    assert student.retry().status_code == 202
    processing.process(_job(session).id)
    assert student.get()["status"] == "completed"


def test_a_pdf_that_kills_the_worker_stops_after_three_attempts(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A killed worker records nothing. Without a limit the job would come back forever."""

    class Killed(BaseException):
        pass

    def kill(_: Path) -> list[str]:
        raise Killed

    student = Student(client, make_pdf(PAGES))
    monkeypatch.setattr(pdf_reader, "extract_pages", kill)
    job_id = _job(session).id
    for _ in range(3):
        with pytest.raises(Killed):
            processing.process(job_id)
        assert student.get()["status"] == "processing"
    processing.process(job_id)
    assert (student.get()["status"], student.get()["error_code"]) == ("failed", "PROCESSING_FAILED")


# --- The same job twice ---


def test_a_finished_job_is_not_done_again(client: TestClient, session: Session) -> None:
    Student(client, LONG_PDF)
    job_id = _job(session).id
    processing.process(job_id)
    before = session.scalars(select(DocumentChunk.id)).all()
    processing.process(job_id)
    session.rollback()
    assert session.scalars(select(DocumentChunk.id)).all() == before


def test_the_same_job_at_the_same_moment_gives_one_result(
    client: TestClient, session: Session
) -> None:
    student = Student(client, LONG_PDF)
    job_id = _job(session).id
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(processing.process, [job_id] * 3))
    assert student.get()["status"] == "completed"
    indexes = session.scalars(
        select(DocumentChunk.chunk_index).order_by(DocumentChunk.chunk_index)
    ).all()
    assert list(indexes) == list(range(len(indexes)))


def test_a_slow_old_attempt_cannot_overwrite_the_new_one(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    student = Student(client, make_pdf(PAGES))
    job_id = _job(session).id
    real = pdf_reader.extract_pages

    def slow(path: Path) -> list[str]:
        monkeypatch.setattr(pdf_reader, "extract_pages", real)
        processing.process(job_id)  # Meanwhile another worker takes over and finishes.
        return ["Old and wrong text that must not be saved."]

    monkeypatch.setattr(pdf_reader, "extract_pages", slow)
    processing.process(job_id)
    assert [c["page_number"] for c in student.chunks()["items"]] == [1, 3]
    assert _job(session).attempts == 2


def test_an_old_attempt_cannot_write_while_the_new_one_is_still_working(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    student = Student(client, make_pdf(PAGES))
    job_id = _job(session).id

    def slow(_: Path) -> list[str]:
        assert processing._claim(job_id)  # Another worker has just started on it.
        return ["Old and wrong text that must not be saved."]

    monkeypatch.setattr(pdf_reader, "extract_pages", slow)
    processing.process(job_id)
    assert _count_chunks(session) == 0
    assert student.get()["status"] == "processing"  # The new attempt is not disturbed.


def test_saving_again_replaces_the_old_chunks(client: TestClient, session: Session) -> None:
    Student(client, make_pdf(PAGES))
    processing.process(_job(session).id)
    session.rollback()
    document = session.scalars(select(Document)).one()
    vectors = embeddings.embed_passages(["Only this one."])
    chunks_repository.replace(session, document, [Chunk(2, "Only this one.", 4)], vectors)
    session.commit()
    assert session.scalars(select(DocumentChunk.content)).all() == ["Only this one."]


def test_the_chunk_query_itself_checks_the_owner(client: TestClient, session: Session) -> None:
    student = Student(client, make_pdf(PAGES))
    processing.process(_job(session).id)
    document_id = uuid.UUID(student.document_id)
    stranger = uuid.uuid4()
    found = chunks_repository.list_page(session, stranger, document_id, limit=10, offset=0)
    assert found == ([], 0)


def test_saving_is_all_or_nothing(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    student = Student(client, make_pdf(PAGES))
    real = chunks_repository.replace

    def broken(*args: Any) -> None:
        real(*args)
        raise OSError("connection lost")

    monkeypatch.setattr(chunks_repository, "replace", broken)
    processing.process(_job(session).id)
    assert _count_chunks(session) == 0
    assert student.get()["status"] == "pending"


def test_document_deleted_during_processing(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    student = Student(client, make_pdf(PAGES))
    real = pdf_reader.extract_pages

    def delete_meanwhile(path: Path) -> list[str]:
        pages = real(path)
        student.delete()
        return pages

    monkeypatch.setattr(pdf_reader, "extract_pages", delete_meanwhile)
    job_id = _job(session).id
    processing.process(job_id)
    assert _count_chunks(session) == 0
    processing.process(job_id)  # And a late message for it is harmless.


@pytest.mark.parametrize("error", [OSError(), UnusableDocument("PDF_UNREADABLE")])
def test_a_problem_with_a_deleted_document_is_ignored(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    student = Student(client, make_pdf(PAGES))

    def delete_and_fail(path: Path) -> list[str]:
        student.delete()
        raise error

    monkeypatch.setattr(pdf_reader, "extract_pages", delete_and_fail)
    job_id = _job(session).id
    with capture_logs() as logs:
        processing.process(job_id)
    assert logs[-1]["event"] == "result_discarded"
    assert _queue_length() == 1  # Only the first message. Nobody tries it again.


def test_the_result_of_a_deleted_document_is_thrown_away(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    student = Student(client, make_pdf(PAGES))

    def delete_at_the_end(texts: list[str]) -> embeddings.Vectors:
        student.delete()
        return np.ones((len(texts), embeddings.DIMENSIONS), dtype=np.float32)

    monkeypatch.setattr(embeddings, "embed_passages", delete_at_the_end)
    with capture_logs() as logs:
        processing.process(_job(session).id)
    assert logs[-1]["event"] == "result_discarded"
    assert not any(line["log_level"] == "error" for line in logs)
    assert _count_chunks(session) == 0


def test_work_stops_when_the_document_is_deleted_during_embedding(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    student = Student(client, LONG_PDF)
    monkeypatch.setattr(processing, "CHUNKS_PER_REPORT", 1)
    calls = 0

    def delete_meanwhile(texts: list[str]) -> embeddings.Vectors:
        nonlocal calls
        calls += 1
        student.delete()
        return np.ones((len(texts), embeddings.DIMENSIONS), dtype=np.float32)

    monkeypatch.setattr(embeddings, "embed_passages", delete_meanwhile)
    processing.process(_job(session).id)
    assert calls == 1  # Not three: nobody wants the rest.


def test_a_long_job_reports_that_it_is_alive(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    student = Student(client, LONG_PDF)
    monkeypatch.setattr(processing, "CHUNKS_PER_REPORT", 1)
    real = embeddings.embed_passages
    requeued = []

    def slow(texts: list[str]) -> embeddings.Vectors:
        requeued.append(jobs.requeue_overdue())
        # Every batch takes so long that the last report is now too old.
        session.execute(update(ProcessingJob).values(next_check_at=datetime.now(UTC)))
        session.commit()
        return real(texts)

    monkeypatch.setattr(embeddings, "embed_passages", slow)
    processing.process(_job(session).id)
    assert requeued == [0, 0, 0]
    assert student.get()["status"] == "completed"


# --- Lost jobs ---


def test_upload_works_when_the_queue_is_down(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def down(_: uuid.UUID) -> None:
        raise ConnectionError("redis is down")

    with monkeypatch.context() as patch:
        patch.setattr(queue, "send_process_document", down)
        student = Student(client, make_pdf(PAGES))
    assert _queue_length() == 0
    assert jobs.requeue_overdue() == 1
    assert _queue_length() == 1
    assert jobs.requeue_overdue() == 0  # Not again every minute.
    processing.process(_job(session).id)
    assert student.get()["status"] == "completed"


@pytest.mark.parametrize("status", ["pending", "processing"])
def test_forgotten_jobs_are_queued_again(client: TestClient, session: Session, status: str) -> None:
    Student(client, make_pdf(PAGES))
    get_redis().flushdb()  # Redis lost everything.
    assert jobs.requeue_overdue() == 0  # A normal waiting time is not a problem yet.
    session.execute(update(ProcessingJob).values(status=status, next_check_at=datetime.now(UTC)))
    session.commit()
    assert jobs.requeue_overdue() == 1
    assert _queue_length() == 1


def test_documents_from_the_previous_version_get_a_job(
    client: TestClient, session: Session
) -> None:
    Student(client, make_pdf(PAGES))
    session.rollback()
    command.downgrade(ALEMBIC, "0003")
    command.upgrade(ALEMBIC, "head")
    assert _job(session).status == "pending"
    assert jobs.requeue_overdue() == 1


def test_documents_without_embeddings_are_processed_again(
    client: TestClient, session: Session
) -> None:
    """Documents that the previous version completed must become searchable."""
    student = Student(client, make_pdf(PAGES))
    processing.process(_job(session).id)
    session.rollback()
    command.downgrade(ALEMBIC, "0004")
    command.upgrade(ALEMBIC, "head")
    assert (student.get()["status"], _count_chunks(session)) == ("pending", 0)
    assert jobs.requeue_overdue() == 1
    processing.process(_job(session).id)
    assert (student.get()["status"], _count_chunks(session)) == ("completed", 2)


# --- Database rules ---


def test_deleting_a_document_deletes_chunks_and_jobs(client: TestClient, session: Session) -> None:
    student = Student(client, make_pdf(PAGES))
    processing.process(_job(session).id)
    assert _count_chunks(session) == 2
    student.delete()
    assert _count_chunks(session) == 0
    assert session.scalar(select(func.count()).select_from(ProcessingJob)) == 0


def test_a_chunk_cannot_belong_to_another_student(client: TestClient, session: Session) -> None:
    student = Student(client, make_pdf(PAGES))
    register(client, "ravi@example.com")
    ravi = session.execute(text("SELECT id FROM users WHERE email LIKE 'ravi%'")).scalar_one()
    session.add(
        DocumentChunk(
            document_id=uuid.UUID(student.document_id),
            user_id=ravi,
            page_number=1,
            chunk_index=0,
            content="x",
            token_count=1,
            embedding=np.ones(embeddings.DIMENSIONS, dtype=np.float32),
            embedding_model=embeddings.MODEL_NAME,
            words=["x"],
        )
    )
    with pytest.raises(IntegrityError, match="fk_document_chunks") as error:
        session.commit()
    assert "parameters hidden" in str(error.value)  # Values never reach our logs.


def test_only_one_active_job_per_document(client: TestClient, session: Session) -> None:
    student = Student(client, make_pdf(PAGES))
    session.add(ProcessingJob(document_id=uuid.UUID(student.document_id)))
    with pytest.raises(IntegrityError, match="uq_processing_jobs_active_document"):
        session.commit()


def test_a_failed_document_always_has_a_reason(client: TestClient, session: Session) -> None:
    Student(client, make_pdf(PAGES))
    with pytest.raises(IntegrityError, match="ck_documents_error_if_failed"):
        session.execute(update(Document).values(status="failed"))
