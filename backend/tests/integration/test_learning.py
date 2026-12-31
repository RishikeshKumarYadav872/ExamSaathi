"""From real PDFs to study material. The tests call the same function as the study worker, so
they can stop it at exact moments. Only the writing itself is fake."""

import json
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor, wait
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from structlog.testing import capture_logs

from app.api.v1 import learning as learning_api
from app.core.config import get_settings
from app.core.database import get_engine
from app.core.rate_limit import RateLimit
from app.core.redis import get_redis
from app.models import Document, DocumentChunk, StudyItem, StudyMaterial
from app.providers.llm import LlmReply, LlmUnavailable, get_llm
from app.services import search, study, study_work
from app.worker import queue
from tests.fake_gemini import obedient_reply
from tests.integration.test_search import Student, _process_all
from tests.pdf_files import make_pdf

pytestmark = pytest.mark.integration

URL = "/api/v1/learning"
PAGES = [
    "Processes are running programs with their own memory.",
    "Threads share the memory of one process.",
    "Deadlock means that processes wait in a circle.",
    "Paging divides memory into blocks of one size.",
    "Segmentation divides memory into logical parts.",
    "Files are stored in blocks on the disk.",
]
OTHER = ["Deadlock needs four conditions at the same time."]
KINDS: dict[str, tuple[str, dict[str, Any]]] = {
    "overview": ("summary", {"style": "overview"}),
    "chapters": ("summary", {"style": "chapters"}),
    "notes": ("summary", {"style": "notes"}),
    "important_questions": ("quiz", {"type": "important_questions", "count": 4}),
    "short_answer": ("quiz", {"type": "short_answer", "count": 4}),
    "multiple_choice": ("quiz", {"type": "multiple_choice", "count": 4}),
    "flashcards": ("flashcards", {"count": 4}),
}


class FakeWriter:
    """Repeats every passage, unless a test wants something else."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.before_reply: Callable[[int], None] | None = None  # Gets the number of the call.
        self.verdict = "supported"

    @property
    def read(self) -> list[str]:
        """All passages that were given to the writer, in order."""
        return [p["text"] for call in self.calls if "task" in call for p in call["passages"]]

    def generate_json(self, *, instructions: str, data: str, schema: dict[str, Any]) -> LlmReply:
        received = json.loads(data)
        self.calls.append(received)
        # A slow model must not keep a database connection busy.
        assert get_engine().pool.checkedout() == 0  # type: ignore[attr-defined]
        if self.before_reply:
            self.before_reply(len(self.calls))
        reply = obedient_reply(received)
        for verdict in reply.get("verdicts", []):
            verdict["verdict"] = self.verdict
        return LlmReply(json.dumps(reply), "fake-model", input_tokens=100, output_tokens=10)


@pytest.fixture
def writer(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeWriter]:
    fake = FakeWriter()
    app.dependency_overrides[get_llm] = lambda: fake
    monkeypatch.setattr(study_work, "get_study_llm", lambda: fake)
    monkeypatch.setattr(get_settings(), "study_part_passages", 2)
    monkeypatch.setattr(learning_api, "STUDY_PER_MINUTE", RateLimit("test-minute", 1000, 60))
    monkeypatch.setattr(learning_api, "STUDY_PER_DAY", RateLimit("test-day", 1000, 60))
    yield fake
    app.dependency_overrides.clear()


class Learner(Student):
    def call(self, method: str, path: str = "", **options: Any) -> Any:
        return self.client.request(method, URL + path, headers=self.headers, **options)

    def ask_for(self, kind: str, document_id: str, **changes: Any) -> Any:
        path, body = KINDS[kind]
        return self.call("POST", f"/{path}", json={"document_id": document_id, **body, **changes})

    def make(self, kind: str, document_id: str, **changes: Any) -> dict[str, Any]:
        """Ask, let the worker do it once, and return the result."""
        response = self.ask_for(kind, document_id, **changes)
        assert response.status_code == 202, response.text
        return self.work(response.json()["id"])

    def work(self, material_id: str) -> dict[str, Any]:
        study_work.make(uuid.UUID(material_id))
        return self.get(material_id)

    def get(self, material_id: str) -> dict[str, Any]:
        response = self.call("GET", f"/{material_id}")
        assert response.status_code == 200, response.text
        result: dict[str, Any] = response.json()
        return result


@pytest.fixture
def asha(client: TestClient, writer: FakeWriter) -> Learner:
    return Learner(client)


@pytest.fixture
def book(asha: Learner, session: Session) -> str:
    document_id = asha.upload("os.pdf", PAGES)
    _process_all(session)
    return document_id


def _row(session: Session, material_id: str) -> StudyMaterial:
    session.rollback()
    query = select(StudyMaterial).where(StudyMaterial.id == uuid.UUID(material_id))
    return session.scalars(query.execution_options(populate_existing=True)).one()


def _count(session: Session, model: type[StudyMaterial] | type[StudyItem]) -> int:
    session.rollback()
    count = session.scalar(select(func.count()).select_from(model)) or 0
    session.rollback()  # Gives the connection back: see FakeWriter.
    return count


def _texts(material: dict[str, Any]) -> list[str]:
    return [item["text"] for section in material["sections"] for item in section["items"]]


def _worker_died(session: Session) -> None:
    """Nothing was heard from it for too long, and the timer noticed."""
    session.execute(update(StudyMaterial).values(next_check_at=datetime.now(UTC)))
    session.commit()
    assert study_work.requeue_overdue() == 1


def _busy_from(call: int) -> Callable[[int], None]:
    def fail(number: int) -> None:
        if number >= call:
            raise LlmUnavailable

    return fail


# --- The normal way ---


def test_from_pdf_to_a_chapter_summary(
    client: TestClient, asha: Learner, session: Session, writer: FakeWriter
) -> None:
    marks = [(0, "Processes", 1), (0, "Memory", 4)]
    files = {"file": ("os.pdf", make_pdf(PAGES, bookmarks=marks), "application/pdf")}
    url = "/api/v1/documents"
    book = client.post(f"{url}/upload", headers=asha.headers, files=files).json()["id"]
    assert asha.ask_for("chapters", book).json()["error"]["code"] == "DOCUMENT_NOT_READY"
    _process_all(session)
    chapters = client.get(f"{url}/{book}/chapters", headers=asha.headers).json()["items"]
    assert chapters == [
        {"title": "Processes", "first_page": 1, "last_page": 3},
        {"title": "Memory", "first_page": 4, "last_page": 6},
    ]

    response = asha.ask_for("chapters", book)
    assert response.status_code == 202
    waiting = response.json()
    assert (waiting["status"], waiting["steps_done"]) == ("pending", 0)
    assert waiting["documents"] == [{"id": book, "display_name": "os.pdf"}]
    assert get_redis().llen("study") == 1  # Not in the queue of the worker that opens PDFs.

    result = asha.work(waiting["id"])
    assert (result["status"], result["steps_done"], result["steps_total"]) == ("completed", 4, 4)
    assert [(s["title"], s["first_page"], s["last_page"]) for s in result["sections"]] == [
        ("Processes", 1, 3),
        ("Memory", 4, 6),
    ]
    assert _texts(result) == PAGES
    source = result["sections"][1]["items"][0]["sources"][0]
    assert source == {"document_id": book, "page_number": 4, "excerpt": PAGES[3].rstrip(".")}
    assert writer.read == PAGES
    row = _row(session, waiting["id"])
    assert (row.model, row.input_tokens, row.output_tokens) == ("fake-model", 800, 80)
    assert row.finished_at is not None


@pytest.mark.parametrize("kind", KINDS)
def test_every_kind_works(asha: Learner, book: str, kind: str) -> None:
    result = asha.make(kind, book)
    assert (result["kind"], result["status"]) == (kind, "completed")
    items = [item for section in result["sections"] for item in section["items"]]
    assert 3 <= len(items) <= 6
    for item in items:
        facts = item["answer"] if item["type"] == "question" else [item]
        for fact in facts:
            assert [s["document_id"] for s in fact["sources"]] == [book]
            page = fact["sources"][0]["page_number"]
            assert fact["sources"][0]["excerpt"] in PAGES[page - 1]
    if kind == "multiple_choice":
        assert all(item["options"][item["correct"]] in PAGES for item in items)
    if kind == "notes":
        assert items[0]["term"] == "Processes"


def test_a_long_overview_keeps_the_best_points_in_order(
    asha: Learner, book: str, monkeypatch: pytest.MonkeyPatch, session: Session
) -> None:
    monkeypatch.setattr(study_work, "POINTS_IN_OVERVIEW", 2)
    result = asha.make("overview", book)
    assert result["steps_total"] == 4  # Three parts, and choosing.
    assert _texts(result) == PAGES[:2]
    assert _count(session, StudyItem) == 2


def test_only_the_chosen_pages_are_read(asha: Learner, book: str, writer: FakeWriter) -> None:
    result = asha.make("notes", book, first_page=2, last_page=3)
    assert writer.read == PAGES[1:3]
    assert (result["first_page"], result["last_page"]) == (2, 3)


def test_two_documents_are_compared(asha: Learner, book: str, session: Session) -> None:
    other = asha.upload("exam.pdf", OTHER)
    _process_all(session)
    body = {"document_ids": [other, book], "topic": "What is a deadlock?"}
    response = asha.call("POST", "/compare", json=body)
    assert response.status_code == 202, response.text
    result = asha.work(response.json()["id"])
    assert result["status"] == "completed"
    assert [d["id"] for d in result["documents"]] == [other, book]  # As the student chose.
    [aspect] = result["sections"][0]["items"]
    assert aspect["relation"] == "same"
    assert [
        (d["document_id"], d["points"][0]["sources"][0]["page_number"]) for d in aspect["documents"]
    ] == [(other, 1), (book, 3)]


def test_the_list_is_newest_first_and_can_be_filtered(
    asha: Learner, book: str, session: Session
) -> None:
    other = asha.upload("exam.pdf", OTHER)
    _process_all(session)
    first = asha.make("overview", book)["id"]
    second = asha.make("flashcards", other)["id"]
    listed = asha.call("GET").json()
    assert [item["id"] for item in listed["items"]] == [second, first]
    assert "sections" not in listed["items"][0]
    filtered = asha.call("GET", f"?document_id={book}").json()
    assert ([item["id"] for item in filtered["items"]], filtered["total"]) == ([first], 1)
    assert asha.call("GET", "?limit=1&offset=1").json()["items"][0]["id"] == first


# --- Rules for asking ---


def test_other_students_see_and_change_nothing(
    client: TestClient, asha: Learner, book: str, session: Session
) -> None:
    mine = asha.make("overview", book)["id"]
    ravi = Learner(client, "ravi@example.com")
    own = ravi.upload("own.pdf", OTHER)
    _process_all(session)
    assert ravi.call("GET").json() == {"items": [], "total": 0}
    assert ravi.call("GET", f"?document_id={book}").json()["total"] == 0
    for method, path in [("GET", ""), ("DELETE", ""), ("POST", "/retry")]:
        response = ravi.call(method, f"/{mine}{path}")
        assert (response.status_code, response.json()["error"]["code"]) == (
            404,
            "MATERIAL_NOT_FOUND",
        )
    assert ravi.ask_for("overview", book).status_code == 404
    body = {"document_ids": [own, book], "topic": "deadlock"}
    assert ravi.call("POST", "/compare", json=body).status_code == 404
    chapters = client.get(f"/api/v1/documents/{book}/chapters", headers=ravi.headers)
    assert chapters.status_code == 404
    assert _count(session, StudyMaterial) == 1
    assert asha.get(mine)["status"] == "completed"
    assert client.get(f"{URL}/{mine}").status_code == 401
    assert client.post(f"{URL}/summary", json={"document_id": book}).status_code == 401


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("summary", {"first_page": 2}),
        ("summary", {"first_page": 3, "last_page": 2}),
        ("summary", {"first_page": 0, "last_page": 2}),
        ("summary", {"style": "poem"}),
        ("summary", {"user_id": "someone"}),
        ("quiz", {"count": 0}),
        ("quiz", {"count": 16}),
        ("flashcards", {"count": 31}),
    ],
)
def test_senseless_requests_are_refused(
    asha: Learner, session: Session, path: str, body: dict[str, Any]
) -> None:
    response = asha.call("POST", f"/{path}", json={"document_id": str(uuid.uuid4()), **body})
    assert response.status_code == 422
    assert _count(session, StudyMaterial) == 0


def test_a_comparison_needs_a_topic_and_different_documents(asha: Learner, book: str) -> None:
    for body in (
        {"document_ids": [book], "topic": "deadlock"},
        {"document_ids": [book, book], "topic": "deadlock"},
        {"document_ids": [book, str(uuid.uuid4())], "topic": "  "},
        {"document_ids": [str(uuid.uuid4()) for _ in range(5)], "topic": "deadlock"},
    ):
        assert asha.call("POST", "/compare", json=body).status_code == 422


def test_problems_are_reported_before_any_work(
    asha: Learner, book: str, monkeypatch: pytest.MonkeyPatch, writer: FakeWriter
) -> None:
    empty = asha.ask_for("notes", book, first_page=50, last_page=60)
    assert empty.json()["error"]["code"] == "NO_TEXT_ON_PAGES"
    monkeypatch.setattr(get_settings(), "study_max_parts", 2)
    long = asha.ask_for("notes", book)
    assert (long.status_code, long.json()["error"]["code"]) == (422, "TOO_LONG")
    assert "66%" in long.json()["error"]["message"]
    assert asha.ask_for("notes", book, first_page=1, last_page=4).status_code == 202
    assert asha.ask_for("multiple_choice", book).status_code == 202  # Reads only some parts.
    assert writer.calls == []


def test_without_a_key_nothing_is_created(app: FastAPI, asha: Learner, session: Session) -> None:
    app.dependency_overrides.clear()
    response = asha.ask_for("overview", str(uuid.uuid4()))
    assert response.json()["error"]["code"] == "ANSWERS_NOT_CONFIGURED"
    assert _count(session, StudyMaterial) == 0


def test_only_a_few_can_run_at_once(asha: Learner, book: str, session: Session) -> None:
    with ThreadPoolExecutor(8) as pool:
        responses = list(pool.map(lambda _: asha.ask_for("overview", book), range(8)))
    codes = sorted(response.status_code for response in responses)
    assert codes == [202] * study.MAX_ACTIVE + [409] * (8 - study.MAX_ACTIVE)
    assert _count(session, StudyMaterial) == study.MAX_ACTIVE
    done = next(r.json()["id"] for r in responses if r.status_code == 202)
    asha.work(done)
    assert asha.ask_for("overview", book).status_code == 202


def test_a_retry_is_limited_too(
    asha: Learner, book: str, writer: FakeWriter, session: Session
) -> None:
    writer.verdict = "partly"
    failed = asha.make("overview", book)["id"]
    for _ in range(study.MAX_ACTIVE):
        assert asha.ask_for("overview", book).status_code == 202
    response = asha.call("POST", f"/{failed}/retry")
    assert response.json()["error"]["code"] == "TOO_MANY_RUNNING"


def test_the_limits_count_only_my_own_material(
    client: TestClient, asha: Learner, book: str, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ravi = Learner(client, "ravi@example.com")
    ravis = ravi.upload("notes.pdf", OTHER)
    _process_all(session)
    monkeypatch.setattr(study, "MAX_MATERIALS", study.MAX_ACTIVE)
    for _ in range(study.MAX_ACTIVE):
        assert asha.ask_for("overview", book).status_code == 202
    assert ravi.ask_for("overview", ravis).status_code == 202


def test_there_are_limits_for_storage_and_time(
    asha: Learner, book: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    asha.make("overview", book)
    monkeypatch.setattr(study, "MAX_MATERIALS", 1)
    assert asha.ask_for("overview", book).json()["error"]["code"] == "MATERIAL_LIMIT_REACHED"
    monkeypatch.setattr(learning_api, "STUDY_PER_DAY", RateLimit("test-few", 1, 60))
    assert asha.ask_for("overview", book).status_code == 409
    assert asha.ask_for("overview", book).status_code == 429


# --- Interruptions ---


def test_a_busy_model_costs_nothing_twice(
    asha: Learner, book: str, writer: FakeWriter, session: Session
) -> None:
    writer.before_reply = _busy_from(4)  # The check of the second part.
    result = asha.make("notes", book)
    assert (result["status"], result["steps_done"], result["steps_total"]) == ("pending", 1, 3)
    assert result["sections"] == []  # Not finished, so not shown.
    row = _row(session, result["id"])
    assert row.input_tokens == 300  # Also the call whose result was lost.
    assert row.next_check_at > datetime.now(UTC) + timedelta(seconds=30)
    assert result["continues_at"] is None  # Only a short wait.
    assert study_work.requeue_overdue() == 0

    writer.before_reply = None
    session.execute(update(StudyMaterial).values(next_check_at=datetime.now(UTC)))
    session.commit()
    get_redis().flushdb()
    assert study_work.requeue_overdue() == 1
    assert get_redis().llen("study") == 1
    assert study_work.requeue_overdue() == 0  # Not again a moment later.
    writer.calls.clear()
    result = asha.work(result["id"])
    assert result["status"] == "completed"
    assert writer.read == PAGES[2:]
    assert _texts(result) == PAGES

    # Finished material is left alone, even if an old message is still in the queue.
    before = _row(session, result["id"]).attempts
    session.execute(update(StudyMaterial).values(next_check_at=datetime.now(UTC)))
    session.commit()
    assert study_work.requeue_overdue() == 0
    asha.work(result["id"])
    assert _row(session, result["id"]).attempts == before


def test_after_several_failures_it_waits_for_the_student(
    asha: Learner, book: str, writer: FakeWriter, session: Session
) -> None:
    writer.before_reply = _busy_from(3)
    material_id = asha.make("notes", book)["id"]
    waits = []
    for _ in range(study_work.MAX_FAILURES - 1):
        assert asha.get(material_id)["status"] == "pending"
        left = _row(session, material_id).next_check_at - datetime.now(UTC)
        waits.append(round(left.total_seconds() / 60))
        session.rollback()
        asha.work(material_id)
    assert waits == [1, 1, 2]  # The first attempt made progress, so its failure was number zero.
    asha.work(material_id)
    failed = asha.get(material_id)
    assert (failed["status"], failed["error_code"]) == ("failed", "MODEL_UNAVAILABLE")
    assert "continues where it stopped" in failed["error_message"]
    asked = len(writer.calls)
    asha.work(material_id)  # A late message in the queue changes nothing.
    assert len(writer.calls) == asked

    writer.before_reply = None
    writer.calls.clear()
    retried = asha.call("POST", f"/{material_id}/retry")
    assert (retried.status_code, retried.json()["status"]) == (202, "pending")
    assert asha.call("POST", f"/{material_id}/retry").status_code == 409
    assert _texts(asha.work(material_id)) == PAGES
    assert writer.read == PAGES[2:]


def test_at_the_daily_limit_it_waits_until_calls_are_free_again(
    asha: Learner, book: str, writer: FakeWriter, session: Session
) -> None:
    def limit(call: int) -> None:
        if call >= 4:
            raise LlmUnavailable(limit_reached=True, wait_seconds=77_472)

    writer.before_reply = limit
    waiting = asha.make("notes", book)
    assert (waiting["status"], waiting["steps_done"]) == ("pending", 1)
    row = _row(session, waiting["id"])
    assert row.next_check_at > datetime.now(UTC) + timedelta(seconds=77_400)
    assert datetime.fromisoformat(waiting["continues_at"]) == row.next_check_at
    session.rollback()
    listed = asha.call("GET").json()["items"][0]
    assert listed["continues_at"] == waiting["continues_at"]
    assert "next_check_at" not in listed
    assert study_work.requeue_overdue() == 0  # No useless tries until then.

    # Never longer than a day, whatever the service says.
    writer.before_reply = lambda _: (_ for _ in ()).throw(
        LlmUnavailable(limit_reached=True, wait_seconds=10**9)
    )
    asha.work(waiting["id"])
    left = _row(session, waiting["id"]).next_check_at - datetime.now(UTC)
    assert timedelta(hours=23) < left <= timedelta(days=1)
    session.rollback()

    writer.before_reply = None
    done = asha.work(waiting["id"])
    assert (done["status"], done["continues_at"]) == ("completed", None)
    assert _texts(done) == PAGES


def test_progress_resets_the_count_of_failures(
    asha: Learner, book: str, writer: FakeWriter, session: Session
) -> None:
    material_id = asha.ask_for("notes", book).json()["id"]
    session.execute(update(StudyMaterial).values(failures=study_work.MAX_FAILURES - 1))
    session.commit()
    for _ in range(3):  # One part works, then the model is busy.
        writer.calls.clear()
        writer.before_reply = _busy_from(3)
        asha.work(material_id)
    assert asha.get(material_id)["status"] == "completed"


def test_an_unknown_error_reveals_nothing(
    asha: Learner, book: str, writer: FakeWriter, session: Session
) -> None:
    def explode(_: int) -> None:
        raise RuntimeError(PAGES[0])

    writer.before_reply = explode
    with capture_logs() as logs:
        material_id = asha.make("overview", book)["id"]
        for _ in range(study_work.MAX_FAILURES):
            asha.work(material_id)
    assert asha.get(material_id)["error_code"] == "STUDY_FAILED"
    assert any(log["event"] == "study_error" for log in logs)
    assert PAGES[0] not in str(logs)


def test_material_that_crashes_the_worker_is_given_up(
    asha: Learner, book: str, writer: FakeWriter, session: Session
) -> None:
    def die(_: int) -> None:
        raise SystemExit

    writer.before_reply = die
    material_id = asha.ask_for("overview", book).json()["id"]
    for _ in range(study_work.MAX_FAILURES):
        with pytest.raises(SystemExit):
            asha.work(material_id)
        _worker_died(session)
    assert asha.work(material_id)["error_code"] == "STUDY_FAILED"
    assert len(writer.calls) == study_work.MAX_FAILURES


def test_two_messages_do_not_start_the_work_twice(
    asha: Learner, book: str, writer: FakeWriter, session: Session
) -> None:
    material_id = asha.ask_for("notes", book).json()["id"]
    # The second process of the worker finds another message, during every single call.
    writer.before_reply = lambda _: study_work.make(uuid.UUID(material_id))
    result = asha.work(material_id)
    assert result["status"] == "completed"
    assert _texts(result) == PAGES
    assert len(writer.calls) == 2 * result["steps_total"]  # Each part is written and checked once.
    assert _row(session, material_id).attempts == 1


def test_only_the_newest_worker_may_save(
    asha: Learner, book: str, writer: FakeWriter, session: Session
) -> None:
    material_id = asha.ask_for("notes", book).json()["id"]

    def second_worker(call: int) -> None:
        if call == 3:
            writer.before_reply = None
            _worker_died(session)
            study_work.make(uuid.UUID(material_id))

    writer.before_reply = second_worker
    result = asha.work(material_id)
    assert result["status"] == "completed"
    assert _texts(result) == PAGES
    assert _count(session, StudyItem) == len(PAGES)


def test_an_old_worker_cannot_disturb_a_running_one(
    asha: Learner, book: str, writer: FakeWriter, session: Session
) -> None:
    material_id = asha.ask_for("notes", book).json()["id"]

    def die(_: int) -> None:
        raise SystemExit

    def second_worker(call: int) -> None:
        if call == 3:  # The first worker is slow with the second part.
            writer.before_reply = die
            _worker_died(session)
            with pytest.raises(SystemExit):
                study_work.make(uuid.UUID(material_id))
            writer.before_reply = None

    writer.before_reply = second_worker
    result = asha.work(material_id)
    assert (result["status"], result["steps_done"]) == ("processing", 1)
    assert _count(session, StudyItem) == 2


def test_a_slow_worker_cannot_change_material_that_was_given_up(
    asha: Learner, book: str, writer: FakeWriter, session: Session
) -> None:
    material_id = asha.ask_for("notes", book).json()["id"]

    def give_up(call: int) -> None:
        if call == 3:
            session.execute(update(StudyMaterial).values(failures=study_work.MAX_FAILURES))
            _worker_died(session)
            study_work.make(uuid.UUID(material_id))

    writer.before_reply = give_up
    result = asha.work(material_id)
    assert (result["status"], result["steps_done"]) == ("failed", 1)


def test_a_working_worker_is_not_overdue(
    asha: Learner, book: str, writer: FakeWriter, session: Session
) -> None:
    material_id = asha.ask_for("overview", book, first_page=1, last_page=1).json()["id"]
    left = []

    def look(_: int) -> None:
        left.append(_row(session, material_id).next_check_at - datetime.now(UTC))
        session.rollback()

    writer.before_reply = look
    asha.work(material_id)
    assert len(left) == 2
    assert min(left) > study.QUEUE_PATIENCE + timedelta(minutes=5)


def test_text_that_disappears_costs_no_calls(
    asha: Learner, book: str, writer: FakeWriter, session: Session
) -> None:
    other = asha.upload("exam.pdf", OTHER)
    _process_all(session)

    def remove_text(call: int) -> None:
        if call == 2:
            session.execute(
                delete(DocumentChunk).where(DocumentChunk.document_id == uuid.UUID(book))
            )
            session.commit()

    writer.before_reply = remove_text
    assert _texts(asha.make("notes", book)) == PAGES[:2]
    assert len(writer.calls) == 2
    body = {"document_ids": [other, book], "topic": "deadlock"}
    result = asha.work(asha.call("POST", "/compare", json=body).json()["id"])
    assert result["error_code"] == "NOTHING_SUPPORTED"
    assert len(writer.calls) == 2


def test_unsupported_text_is_never_shown(asha: Learner, book: str, writer: FakeWriter) -> None:
    writer.verdict = "partly"
    failed = asha.make("notes", book)
    assert (failed["status"], failed["error_code"]) == ("failed", "NOTHING_SUPPORTED")
    writer.verdict = "supported"
    writer.calls.clear()
    asha.call("POST", f"/{failed['id']}/retry")
    assert _texts(asha.work(failed["id"])) == PAGES
    assert writer.read == PAGES  # Everything again, from the beginning.


def test_a_lost_queue_does_not_lose_the_request(
    asha: Learner, book: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_: uuid.UUID) -> None:
        raise ConnectionError

    with monkeypatch.context() as patch:
        patch.setattr(queue, "send_make_study_material", broken)
        assert asha.ask_for("overview", book).status_code == 202
    assert study_work.requeue_overdue() == 1


# --- Deleting ---


def test_deleting_stops_the_work(
    asha: Learner, book: str, writer: FakeWriter, session: Session
) -> None:
    material_id = asha.ask_for("notes", book).json()["id"]

    def delete(call: int) -> None:
        if call == 3:
            assert asha.call("DELETE", f"/{material_id}").status_code == 204

    writer.before_reply = delete
    study_work.make(uuid.UUID(material_id))
    assert len(writer.calls) == 4  # The third part was never read.
    assert asha.call("GET", f"/{material_id}").status_code == 404
    assert _count(session, StudyItem) == 0


@pytest.mark.parametrize(
    ("moment", "calls"),
    [
        ("_start", 0),
        ("_save_step", 2),
        ("_keep_best", 6),  # After three parts with two calls each.
        ("choose_best", 7),
        ("_complete", 7),
        ("_wait_or_give_up", 1),
    ],
)
def test_deleting_is_safe_at_every_moment(
    asha: Learner,
    book: str,
    writer: FakeWriter,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
    moment: str,
    calls: int,
) -> None:
    """Deletes the material right before one step of the work."""
    monkeypatch.setattr(study_work, "POINTS_IN_OVERVIEW", 2)
    material_id = asha.ask_for("overview", book).json()["id"]
    step = getattr(study_work, moment)

    def delete_first(*arguments: Any) -> Any:
        assert asha.call("DELETE", f"/{material_id}").status_code == 204
        return step(*arguments)

    monkeypatch.setattr(study_work, moment, delete_first)
    if moment == "_wait_or_give_up":
        writer.before_reply = _busy_from(1)
    with capture_logs() as logs:
        study_work.make(uuid.UUID(material_id))
    assert len(writer.calls) == calls
    assert logs[-1]["event"] == "study_discarded"
    # A broken check would crash, and the net for unknown errors would hide it.
    assert not any(line["event"] == "study_error" for line in logs)
    assert (_count(session, StudyMaterial), _count(session, StudyItem)) == (0, 0)


def test_a_document_cannot_disappear_while_a_request_is_saved(
    client: TestClient, asha: Learner, book: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    check = search.check_selection
    url = f"/api/v1/documents/{book}"

    with ThreadPoolExecutor(1) as pool:

        def check_slowly(*args: Any) -> None:
            check(*args)
            deleting.append(pool.submit(client.delete, url, headers=asha.headers))
            wait(deleting, timeout=1)
            blocked.append(not deleting[0].done())

        blocked: list[bool] = []
        deleting: list[Future[Any]] = []
        monkeypatch.setattr(search, "check_selection", check_slowly)
        # 404: saved, but already deleted again when we wanted to show it.
        assert asha.ask_for("overview", book).status_code in (202, 404)
        assert blocked == [True]
        assert deleting[0].result().status_code == 204
    assert asha.call("GET").json()["total"] == 0


def test_a_deleted_document_takes_its_material_along(
    client: TestClient, asha: Learner, book: str, session: Session, writer: FakeWriter
) -> None:
    other = asha.upload("exam.pdf", OTHER)
    _process_all(session)
    asha.make("overview", book)
    body = {"document_ids": [other, book], "topic": "deadlock"}
    asha.work(asha.call("POST", "/compare", json=body).json()["id"])
    kept = asha.make("overview", other)["id"]
    running = asha.ask_for("notes", book).json()["id"]

    def delete(_: int) -> None:
        writer.before_reply = None
        url = f"/api/v1/documents/{book}"
        assert client.delete(url, headers=asha.headers).status_code == 204

    writer.before_reply = delete
    study_work.make(uuid.UUID(running))
    assert [item["id"] for item in asha.call("GET").json()["items"]] == [kept]
    session.rollback()
    contents = " ".join(str(c) for c in session.scalars(select(StudyItem.content)))
    assert not any(page.rstrip(".") in contents for page in PAGES)


def test_the_database_itself_protects_the_connection(
    asha: Learner, book: str, session: Session
) -> None:
    asha.make("overview", book)
    session.rollback()
    with pytest.raises(IntegrityError):
        session.execute(text("DELETE FROM documents WHERE id = :id"), {"id": book})
        session.commit()
    session.rollback()
    session.execute(text("DELETE FROM users"))  # But a whole account can go.
    session.commit()
    assert _count(session, StudyMaterial) == _count(session, StudyItem) == 0


def test_documents_from_before_have_no_chapters(
    client: TestClient, asha: Learner, book: str, session: Session
) -> None:
    session.execute(update(Document).values(chapters=None))
    session.commit()
    url = f"/api/v1/documents/{book}/chapters"
    assert client.get(url, headers=asha.headers).json() == {"items": []}
    result = asha.make("chapters", book)
    assert [section["title"] for section in result["sections"]] == [None] * 3
