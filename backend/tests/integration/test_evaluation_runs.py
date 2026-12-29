"""Runs in the database: who may start them, and what happens if something stops them. The
tests call the same function as the worker. Search is real, only Gemini is fake."""

import json
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from structlog.testing import capture_logs

from app.core.config import get_settings
from app.core.database import get_engine
from app.evaluation.dataset import load_dataset
from app.evaluation.library import Library, Method
from app.make_admin import make_admin
from app.models import EvaluationResult, EvaluationRun, User
from app.providers.llm import LlmReply, LlmUnavailable
from app.repositories import evaluation as runs
from app.repositories.chunks import SearchHit
from app.services import evaluation, evaluation_work
from app.worker import queue
from tests.fake_gemini import fill_form, obedient_reply
from tests.integration.conftest import bearer, login, register

pytestmark = pytest.mark.integration

URL = "/api/v1/evaluation"
CHOSEN = ("test-one-1", "test-absent-1", "one-1")


class FakeGemini:
    """Repeats the best passage, and gives the best grade to everything."""

    def __init__(self) -> None:
        self.calls = 0
        self.fails_after: int | None = None
        self.before_reply: Any = None

    def generate_json(self, *, instructions: str, data: str, schema: dict[str, Any]) -> LlmReply:
        # A slow model must not keep a database connection busy.
        assert get_engine().pool.checkedout() == 0  # type: ignore[attr-defined]
        if self.fails_after is not None and self.calls >= self.fails_after:
            raise LlmUnavailable
        self.calls += 1
        if self.before_reply:
            self.before_reply(self.calls)
        try:
            reply = obedient_reply(json.loads(data))
        except ValueError:
            reply = fill_form(schema)
        return LlmReply(json.dumps(reply), "gemini-3.5-flash-lite", 100, 10)


@pytest.fixture
def gemini(monkeypatch: pytest.MonkeyPatch) -> FakeGemini:
    fake = FakeGemini()
    settings = get_settings()
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("fake"))
    monkeypatch.setattr(settings, "evaluation_seconds_between_calls", 0)
    monkeypatch.setattr(evaluation_work, "get_study_llm", lambda: fake)
    monkeypatch.setattr(evaluation_work, "get_judge_llm", lambda: fake)
    chosen = [q for q in load_dataset().questions if q.id in CHOSEN]

    def few_questions(kind: str) -> list[Any]:
        return [q for q in chosen if q.evidence] if kind == "search" else chosen

    monkeypatch.setattr(evaluation, "questions_for", few_questions)
    monkeypatch.setattr(evaluation_work, "questions_for", few_questions)
    return fake


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    runs: list[uuid.UUID] = []
    monkeypatch.setattr(queue, "send_evaluate", runs.append)
    return runs


class Admin:
    def __init__(self, client: TestClient, session: Session) -> None:
        register(client)
        self.headers = bearer(login(client))
        self.client = client
        assert make_admin(session, " Asha@Example.com ")

    def call(self, method: str, path: str, **options: Any) -> Any:
        return self.client.request(method, URL + path, headers=self.headers, **options)

    def start(self, kind: str, **options: Any) -> str:
        response = self.call("POST", "/run", json={"kind": kind, **options})
        assert response.status_code == 202, response.text
        return str(response.json()["id"])

    def get(self, run_id: str) -> dict[str, Any]:
        response = self.call("GET", f"/results/{run_id}")
        assert response.status_code == 200, response.text
        result: dict[str, Any] = response.json()
        return result

    def work(self, run_id: str) -> dict[str, Any]:
        evaluation_work.work(uuid.UUID(run_id))
        return self.get(run_id)


@pytest.fixture
def admin(
    client: TestClient, session: Session, gemini: FakeGemini, sent: list[uuid.UUID]
) -> Iterator[Admin]:
    yield Admin(client, session)


def _count(session: Session, run_id: str) -> int:
    query = select(func.count()).select_from(EvaluationResult)
    return session.scalar(query.where(EvaluationResult.run_id == uuid.UUID(run_id))) or 0


def test_only_admins_can_use_any_of_it(client: TestClient, app: FastAPI, session: Session) -> None:
    register(client)
    headers = bearer(login(client))
    run_id = uuid.uuid4()
    calls = [
        ("POST", "/run"),
        ("GET", "/results"),
        ("GET", f"/results/{run_id}"),
        ("POST", f"/results/{run_id}/continue"),
    ]
    # If somebody adds an endpoint, this list must grow, too.
    paths = [p for p in app.openapi()["paths"] if p.startswith(URL)]
    assert len(paths) == len(calls)
    for method, path in calls:
        body = {"kind": "search"}
        assert client.request(method, URL + path, json=body).status_code == 401
        refused = client.request(method, URL + path, json=body, headers=headers)
        assert refused.json()["error"]["code"] == "FORBIDDEN"
    assert session.scalar(select(func.count()).select_from(EvaluationRun)) == 0


def test_make_admin_changes_only_this_account(client: TestClient, session: Session) -> None:
    register(client)
    register(client, "ravi@example.com")
    assert not make_admin(session, "nobody@example.com")
    assert make_admin(session, "asha@example.com")
    roles = {email: role for email, role in session.execute(select(User.email, User.role))}
    assert roles == {"asha@example.com": "admin", "ravi@example.com": "user"}


def test_search_run(admin: Admin, gemini: FakeGemini, sent: list[uuid.UUID]) -> None:
    empty = admin.call("GET", "/results").json()
    assert empty == {"items": [], "can_measure_answers": True}

    run_id = admin.start("search")
    assert sent == [uuid.UUID(run_id)]
    waiting = admin.get(run_id)
    assert (waiting["status"], waiting["summary"], waiting["results"]) == ("pending", None, [])

    run = admin.work(run_id)
    assert (run["status"], run["steps_done"], run["steps_total"]) == ("completed", 1, 1)
    assert run["finished_at"]
    assert gemini.calls == 0
    splits = run["summary"]["search"]
    assert [(s["split"], s["questions"]) for s in splits] == [("test", 1), ("development", 1)]
    assert set(splits[0]["methods"]) == {"vector", "keywords", "hybrid", "hybrid+"}
    assert splits[0]["methods"]["hybrid+"]["recall_8"] == 1
    assert run["summary"]["answers"] == []
    assert {r["id"] for r in run["results"]} == {"test-one-1", "one-1"}
    assert run["results"][0]["search"]["vector"]["reciprocal_rank"] > 0
    assert run["results"][0]["answer"] is None
    assert run["settings"]["answer_passages"] == get_settings().answer_passages


def test_answers_run_with_judge(admin: Admin, gemini: FakeGemini) -> None:
    run = admin.work(admin.start("answers", method="vector"))
    assert (run["status"], run["method"], run["with_judge"]) == ("completed", "vector", True)
    assert (run["steps_done"], run["steps_total"]) == (6, 6)
    test, development = run["summary"]["answers"]
    assert (test["split"], test["questions"], development["questions"]) == ("test", 2, 1)
    # The fake one answers everything, also what it should refuse.
    assert test["wrongly_answered"]["count"] == 1
    assert test["wrongly_refused"]["count"] == 0
    assert test["right_to_answer_or_refuse"]["count"] == 1
    assert test["faithfulness"] == {"mean": 1, "questions": 2}
    # An absent question has no known answer, so its passages cannot be graded.
    assert test["context_recall"] == {"mean": 1, "questions": 1}
    assert test["answer_cost"] > 0
    assert test["judge_cost"] > test["answer_cost"]
    assert test["latency"]["average_ms"] > 0

    absent = next(r for r in run["results"] if r["id"] == "test-absent-1")
    assert absent["answer"]["status"] == "answered"
    assert absent["answer"]["problems"] == ["answered instead of not_found"]
    assert absent["answer"]["citations"]
    assert absent["search"] is None


def test_the_chosen_method_is_really_used(admin: Admin, monkeypatch: pytest.MonkeyPatch) -> None:
    used: list[Method | None] = []
    search = Library.search

    def spy(self: Library, text: str, limit: int, method: Method | None = None) -> list[SearchHit]:
        used.append(method)
        return search(self, text, limit, method)

    monkeypatch.setattr(Library, "search", spy)
    admin.work(admin.start("answers", method="keywords"))
    assert used == ["keywords"] * 6  # Once to answer and once to judge, for three questions.


def test_answers_run_without_judge(admin: Admin) -> None:
    run = admin.work(admin.start("answers", judge=False))
    assert (run["status"], run["steps_total"], run["method"]) == ("completed", 3, "hybrid+")
    assert run["summary"]["answers"][0]["faithfulness"] is None
    assert run["summary"]["answers"][0]["judge_cost"] is None


def test_answers_need_a_key(admin: Admin, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "gemini_api_key", SecretStr(""))
    response = admin.call("POST", "/run", json={"kind": "answers"})
    assert response.json()["error"]["code"] == "ANSWERS_NOT_CONFIGURED"
    assert admin.call("GET", "/results").json() == {"items": [], "can_measure_answers": False}
    admin.start("search")


@pytest.mark.parametrize(
    "body",
    [{}, {"kind": "all"}, {"kind": "answers", "method": "magic"}, {"kind": "search", "x": 1}],
)
def test_wrong_requests_are_refused(admin: Admin, body: dict[str, Any]) -> None:
    assert admin.call("POST", "/run", json=body).status_code == 422


def test_only_one_run_at_a_time(
    admin: Admin, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    has_active = runs.has_active

    def slowly(session: Session) -> bool:
        result = has_active(session)
        time.sleep(0.1)  # Long enough for the others to look at the same moment.
        return result

    monkeypatch.setattr(runs, "has_active", slowly)

    def start(_: int) -> int:
        status: int = admin.call("POST", "/run", json={"kind": "search"}).status_code
        return status

    with ThreadPoolExecutor(8) as pool:
        assert sorted(pool.map(start, range(8))) == [202] + [409] * 7
    assert session.scalar(select(func.count()).select_from(EvaluationRun)) == 1


def test_it_continues_where_the_free_limit_ended(admin: Admin, gemini: FakeGemini) -> None:
    run_id = admin.start("answers", judge=False)
    gemini.fails_after = 4  # One question needs three calls.
    first = admin.work(run_id)
    assert (first["status"], first["steps_done"], first["error_code"]) == ("pending", 1, None)
    assert first["summary"]["answers"][0]["questions"] == 1
    saved = first["results"][0]

    # That attempt finished a question, so the count of failures in a row starts again.
    for _ in range(evaluation_work.MAX_FAILURES - 1):
        assert admin.work(run_id)["status"] == "pending"
    run = admin.work(run_id)
    assert (run["status"], run["error_code"]) == ("failed", "MODEL_UNAVAILABLE")
    assert "Continue later" in run["error_message"]
    assert run["results"] == [saved]

    gemini.fails_after = None
    gemini.calls = 0
    response = admin.call("POST", f"/results/{run_id}/continue")
    assert (response.status_code, response.json()["status"]) == (202, "pending")
    run = admin.work(run_id)
    assert (run["status"], run["steps_done"]) == ("completed", 3)
    assert gemini.calls == 6  # Only the two missing questions.
    assert saved in run["results"]


def test_a_failing_judge_does_not_lose_the_answer(admin: Admin, gemini: FakeGemini) -> None:
    run_id = admin.start("answers")
    gemini.fails_after = 5
    first = admin.work(run_id)
    assert (first["steps_done"], len(first["results"])) == (1, 1)
    answer = first["results"][0]["answer"]
    assert answer["judge"] is None
    gemini.fails_after = None
    run = admin.work(run_id)
    assert (run["status"], len(run["results"])) == ("completed", 3)
    again = next(r for r in run["results"] if r["id"] == first["results"][0]["id"])["answer"]
    assert again["milliseconds"] == answer["milliseconds"]  # The same answer, not a new one.
    assert again["judge"]["faithfulness"] == 1


def test_only_an_interrupted_run_can_continue(admin: Admin) -> None:
    run_id = admin.start("search")
    path = f"/results/{run_id}/continue"
    assert admin.call("POST", path).json()["error"]["code"] == "EVALUATION_RUNNING"
    admin.work(run_id)
    assert admin.call("POST", path).json()["error"]["code"] == "NOT_INTERRUPTED"
    unknown = admin.call("POST", f"/results/{uuid.uuid4()}/continue")
    assert unknown.json()["error"]["code"] == "EVALUATION_NOT_FOUND"
    assert admin.call("GET", f"/results/{uuid.uuid4()}").status_code == 404


@pytest.mark.parametrize("changed", ["answer_passages", "git_commit"])
def test_results_of_different_settings_are_never_mixed(
    admin: Admin, gemini: FakeGemini, monkeypatch: pytest.MonkeyPatch, changed: str
) -> None:
    run_id = admin.start("answers", judge=False)
    gemini.fails_after = 4
    admin.work(run_id)
    value: Any = 3 if changed == "answer_passages" else "newer"
    monkeypatch.setattr(get_settings(), changed, value)
    gemini.fails_after = None
    run = admin.work(run_id)
    assert (run["status"], run["error_code"]) == ("failed", "SETTINGS_CHANGED")
    assert len(run["results"]) == 1


def test_a_long_run_lets_others_go_first(
    admin: Admin, sent: list[uuid.UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(evaluation_work, "SLICE_SECONDS", 0)
    run_id = admin.start("answers", judge=False)
    for done in (1, 2):
        run = admin.work(run_id)
        assert (run["status"], run["steps_done"]) == ("pending", done)
        assert len(sent) == done + 1
    assert admin.work(run_id)["steps_done"] == 3
    assert admin.work(run_id)["status"] == "completed"


def test_two_messages_do_not_start_a_run_twice(admin: Admin, gemini: FakeGemini) -> None:
    run_id = admin.start("answers", judge=False)
    gemini.before_reply = lambda _: evaluation_work.work(uuid.UUID(run_id))
    run = admin.work(run_id)
    assert (run["status"], len(run["results"])) == ("completed", 3)
    assert gemini.calls == 9


def test_an_old_worker_cannot_write(admin: Admin, gemini: FakeGemini, session: Session) -> None:
    run_id = admin.start("answers", judge=False)

    def another_worker_takes_over(call: int) -> None:
        if call == 3:
            session.execute(update(EvaluationRun).values(next_check_at=datetime.now(UTC)))
            session.commit()
            assert evaluation_work.requeue_overdue() == 1
            assert evaluation_work._claim(uuid.UUID(run_id))
            assert evaluation_work._claim(uuid.UUID(run_id))

    gemini.before_reply = another_worker_takes_over
    run = admin.work(run_id)
    assert (run["status"], run["steps_done"], run["results"]) == ("processing", 0, [])
    assert gemini.calls == 3


def test_a_run_that_kills_every_worker_ends(admin: Admin, session: Session) -> None:
    run_id = admin.start("search")
    session.execute(update(EvaluationRun).values(failures=evaluation_work.MAX_FAILURES))
    session.commit()
    run = admin.work(run_id)
    assert (run["status"], run["error_code"]) == ("failed", "EVALUATION_FAILED")


def test_an_unexpected_error_is_tried_again_and_not_shown(
    admin: Admin, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object) -> None:
        raise RuntimeError("secret detail")

    monkeypatch.setattr(evaluation_work, "measure_search", broken)
    run_id = admin.start("search")
    with capture_logs() as logs:
        for _ in range(evaluation_work.MAX_FAILURES - 1):
            assert admin.work(run_id)["status"] == "pending"
        run = admin.work(run_id)
    assert (run["status"], run["error_code"]) == ("failed", "EVALUATION_FAILED")
    assert "secret" not in json.dumps(run)
    # An error can repeat private text, so only its type is written down.
    assert [log["error_type"] for log in logs if log["event"] == "evaluation_error"] == [
        "RuntimeError"
    ] * evaluation_work.MAX_FAILURES


def test_the_timer_finds_a_forgotten_run(
    admin: Admin, session: Session, sent: list[uuid.UUID]
) -> None:
    run_id = uuid.UUID(admin.start("search"))
    sent.clear()
    assert evaluation_work.requeue_overdue() == 0
    session.execute(
        update(EvaluationRun).values(next_check_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    session.commit()
    assert evaluation_work.requeue_overdue() == 1
    assert evaluation_work.requeue_overdue() == 0
    assert sent == [run_id]

    admin.work(str(run_id))
    session.execute(update(EvaluationRun).values(next_check_at=datetime.now(UTC)))
    session.commit()
    assert evaluation_work.requeue_overdue() == 0  # A finished run stays finished.


def test_a_run_survives_a_broken_queue(
    admin: Admin, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_: uuid.UUID) -> None:
        raise ConnectionError

    monkeypatch.setattr(queue, "send_evaluate", broken)
    admin.start("search")
    sent: list[uuid.UUID] = []
    monkeypatch.setattr(queue, "send_evaluate", sent.append)
    assert evaluation_work.requeue_overdue() == 1
    assert len(sent) == 1


def test_a_finished_run_is_not_measured_again(admin: Admin, session: Session) -> None:
    run_id = admin.start("search")
    first = admin.work(run_id)
    assert admin.work(run_id) == first
    assert _count(session, run_id) == 2


def test_a_new_run_measures_everything_again(admin: Admin, gemini: FakeGemini) -> None:
    first_id = admin.start("answers", judge=False)
    first = admin.work(first_id)
    gemini.calls = 0
    second = admin.work(admin.start("answers", judge=False))
    assert gemini.calls == 9
    assert len(second["results"]) == 3
    times = [[r["answer"]["milliseconds"] for r in run["results"]] for run in (first, second)]
    assert times[0] != times[1]
    assert admin.get(first_id) == first


def test_the_newest_runs_come_first(admin: Admin) -> None:
    ids = []
    for _ in range(3):
        ids.append(admin.start("search"))
        admin.work(ids[-1])
    listed = admin.call("GET", "/results?limit=2").json()["items"]
    assert [run["id"] for run in listed] == [ids[2], ids[1]]
    assert "results" not in listed[0]
    assert admin.call("GET", "/results?limit=0").status_code == 422


@pytest.mark.parametrize(
    "values",
    [
        {"kind": "other"},
        {"status": "failed"},
        {"method": "vector"},
        {"kind": "answers"},
        {"steps_done": 2},
        {"status": "paused"},
    ],
)
def test_the_database_refuses_impossible_runs(session: Session, values: dict[str, Any]) -> None:
    valid = {"kind": "search", "settings": {}, "git_commit": "abc", "steps_total": 1}
    session.add(EvaluationRun(**(valid | values)))
    with pytest.raises(IntegrityError):
        session.flush()
