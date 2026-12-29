"""Live progress and the Stop button, from the request to the database."""

import json
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from structlog.testing import capture_logs

from app.core.database import get_engine
from app.models import Conversation, Message, User
from app.providers.web_search import get_web_search
from app.services import chat, web_answers
from app.services.steps import Steps
from tests.integration.test_chat import (
    BANANA,
    ChatStudent,
    FakeModel,
    _count,
    asha,
    model,
)
from tests.integration.test_search import _process_all
from tests.integration.test_web_answers import FakeWeb

__all__ = ["asha", "model"]  # Fixtures that pytest finds by their names.

pytestmark = pytest.mark.integration


def _stream(student: ChatStudent, path: str = "/chat", **body: Any) -> Any:
    headers = {**student.headers, "Accept": "text/event-stream"}
    if path == "/chat":
        body = {"question": "What is a deadlock?", **body}
    return student.client.post(f"/api/v1{path}", headers=headers, json=body)


def _events(response: Any) -> list[tuple[str, Any]]:
    assert response.status_code == 200, response.text
    pairs = [block.split("\n") for block in response.text.strip().split("\n\n")]
    return [(name.removeprefix("event: "), json.loads(data[6:])) for name, data in pairs]


def test_every_step_and_then_the_saved_answer(
    asha: ChatStudent, model: FakeModel, session: Session
) -> None:
    asha.upload("food.pdf", [BANANA])
    _process_all(session)
    *steps, (last, result) = _events(_stream(asha))
    assert [data["stage"] for _, data in steps] == [
        "understanding",
        "searching",
        "writing",
        "checking",
        "saving",
    ]
    # The student sees which documents are being read, the best one first.
    assert steps[2][1]["reading"] == ["os.pdf", "food.pdf"]
    assert [data["reading"] for name, data in steps if data["stage"] != "writing"] == [[]] * 4
    # No statement leaves the server before it is checked.
    assert all(model.answer not in json.dumps(data) for _, data in steps)
    assert last == "done"
    assert result["answer"]["content"] == "Processes wait for each other. [1]"
    # The same as the saved chat, and the same as the normal reply.
    saved = asha.call("GET", f"/{result['conversation']['id']}").json()
    assert saved["messages"] == [result["question"], result["answer"]]
    assert asha.chat_ok().keys() == result.keys()


def test_wrong_requests_get_normal_errors(
    client: TestClient, asha: ChatStudent, model: FakeModel
) -> None:
    ravi = ChatStudent(client, "ravi@example.com")
    chat_id = asha.chat_ok()["conversation"]["id"]
    empty = _stream(ravi)
    assert (empty.status_code, empty.json()["error"]["code"]) == (409, "NO_DOCUMENTS")
    foreign = _stream(ravi, conversation_id=chat_id)
    assert (foreign.status_code, foreign.json()["error"]["code"]) == (404, "CONVERSATION_NOT_FOUND")
    ravi.headers = {}
    assert _stream(ravi).status_code == 401


def test_a_late_failure_is_an_event_and_saves_nothing(
    asha: ChatStudent, model: FakeModel, session: Session
) -> None:
    model.fail_at = "check"
    name, data = _events(_stream(asha))[-1]
    assert (name, data["error"]["code"]) == ("error", "ANSWER_UNAVAILABLE")
    assert _count(session, Message) == 0


def _steps(student: ChatStudent, session: Session, model: FakeModel) -> Steps[chat.Exchange]:
    return chat.ask(
        session,
        model,
        session.scalars(select(User.id)).one(),
        "What is a deadlock?",
        conversation_id=None,
        document_ids=None,
        mode="document_only",
    )


@pytest.mark.parametrize("steps_before_stop", [1, 2, 3, 4, 5])
def test_stop_at_every_step(
    asha: ChatStudent, model: FakeModel, session: Session, steps_before_stop: int
) -> None:
    work = _steps(asha, session, model)
    for _ in range(steps_before_stop):
        step = next(work)
        # Students who wait must not use up all database connections.
        assert get_engine().pool.checkedout() == 0, step  # type: ignore[attr-defined]
    calls = len(model.understood) + len(model.seen) + len(model.checked)
    with capture_logs() as logs:
        work.close()
    assert len(model.understood) + len(model.seen) + len(model.checked) == calls
    assert _count(session, Conversation) == _count(session, Message) == 0
    # What was used until then still costs money, so it must be in the log.
    [log] = [log for log in logs if log["event"] == "answer_stopped"]
    assert log["input_tokens"] == 300 * calls


def test_progress_of_a_web_search(asha: ChatStudent, model: FakeModel, app: Any) -> None:
    app.dependency_overrides[get_web_search] = FakeWeb
    model.found = False
    answer_id = _events(_stream(asha, mode="document_web"))[-1][1]["answer"]["id"]
    model.found = True
    path = f"/chat/{answer_id}/web-search"
    refused = _stream(asha, path)
    assert (refused.status_code, refused.json()["error"]["code"]) == (
        403,
        "WEB_PERMISSION_REQUIRED",
    )
    *steps, (last, message) = _events(_stream(asha, path, permission=True))
    assert [data["stage"] for _, data in steps] == [
        "understanding",
        "searching",
        "writing",
        "checking",
        "saving",
    ]
    assert steps[2][1]["reading"] == ["history.example"]
    assert (last, message["source_type"]) == ("done", "web")
    # The answer exists already, so there is no progress to show.
    assert _stream(asha, path, permission=True).json() == message


@pytest.mark.parametrize("steps_before_stop", [1, 2, 3, 4, 5])
def test_stop_a_web_search_at_every_step(
    asha: ChatStudent, model: FakeModel, session: Session, app: Any, steps_before_stop: int
) -> None:
    app.dependency_overrides[get_web_search] = FakeWeb
    model.found = False
    answer_id = uuid.UUID(asha.chat_ok(mode="document_web")["answer"]["id"])
    model.found = True
    web = FakeWeb()
    user = session.scalars(select(User)).one()
    calls = len(model.understood) + len(model.seen) + len(model.checked)
    work = web_answers.answer_from_web(session, model, web, user, answer_id, permission=True)
    for _ in range(steps_before_stop):
        step = next(work)
        assert get_engine().pool.checkedout() == 0, step  # type: ignore[attr-defined]
    calls = len(model.understood) + len(model.seen) + len(model.checked) - calls
    # Stopping before the search means that nothing was sent to the search service.
    assert len(web.queries) == (steps_before_stop > 2)
    with capture_logs() as logs:
        work.close()
    assert _count(session, Message) == 2  # The question and the answer from the documents.
    [log] = [log for log in logs if log["event"] == "answer_stopped"]
    assert log["input_tokens"] == 300 * calls
