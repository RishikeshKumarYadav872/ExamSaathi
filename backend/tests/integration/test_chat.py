"""From a real PDF to a saved answer. Only the writing itself is fake: it costs nothing and
lets us force every kind of reply."""

import itertools
import json
import threading
import uuid
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1 import chat as chat_api
from app.core.config import get_settings
from app.core.database import get_engine
from app.core.rate_limit import RateLimit
from app.models import Conversation, Document, Message, MessageCitation
from app.providers.llm import LlmReply, LlmUnavailable, get_llm
from app.repositories import conversations, documents
from app.services import chat
from app.services.sources import NOT_FOUND_MESSAGE
from tests.fake_gemini import obedient_reply
from tests.integration.conftest import bearer, login, register
from tests.integration.test_search import Student, _process_all

pytestmark = pytest.mark.integration

DEADLOCK = "In a deadlock, processes wait for each other in a circle."
BANANA = "Bananas are rich in potassium and grow in warm countries."


class FakeModel:
    """Supports its answer with the best passage, unless a test wants something else."""

    def __init__(self) -> None:
        self.found = True
        self.answer = "Processes wait for each other."
        self.full_question: str | None = None
        self.changes: dict[str, Any] = {}  # Replaces fields in the reply of any step.
        self.fail_at = ""
        self.before_reply: Any = None
        self.before_writing: Any = None
        # What each step received. The three steps are separate calls.
        self.understood: list[dict[str, Any]] = []
        self.seen: list[dict[str, Any]] = []
        self.checked: list[dict[str, Any]] = []

    def generate_json(self, *, instructions: str, data: str, schema: dict[str, Any]) -> LlmReply:
        received = json.loads(data)
        reply = obedient_reply(received)
        if "earlier_messages" in received:
            step, log = "understand", self.understood
            reply["full_question"] = self.full_question or received["question"]
        elif "statements" in received:
            step, log = "check", self.checked
        else:
            step, log = "write", self.seen
            reply["statements"][0]["text"] = self.answer
            if not self.found:
                reply["statements"] = []
            if self.before_writing:
                self.before_writing()
        log.append(received)
        if self.before_reply:
            self.before_reply()
        if self.fail_at in (step, "all"):
            raise LlmUnavailable
        reply |= {name: value for name, value in self.changes.items() if name in reply}
        return LlmReply(json.dumps(reply), "fake-model", input_tokens=300, output_tokens=10)


@pytest.fixture
def model(app: FastAPI) -> Iterator[FakeModel]:
    fake = FakeModel()
    app.dependency_overrides[get_llm] = lambda: fake
    yield fake
    app.dependency_overrides.clear()


class ChatStudent(Student):
    def chat(self, question: str = "What is a deadlock?", **options: Any) -> Any:
        body = {"question": question, **options}
        return self.client.post("/api/v1/chat", headers=self.headers, json=body)

    def chat_ok(self, question: str = "What is a deadlock?", **options: Any) -> dict[str, Any]:
        response = self.chat(question, **options)
        assert response.status_code == 200, response.text
        result: dict[str, Any] = response.json()
        return result

    def call(self, method: str, path: str = "", **options: Any) -> Any:
        url = f"/api/v1/conversations{path}"
        return self.client.request(method, url, headers=self.headers, **options)


@pytest.fixture
def asha(client: TestClient, session: Session) -> ChatStudent:
    student = ChatStudent(client)
    student.upload("os.pdf", [DEADLOCK, BANANA])
    _process_all(session)
    return student


def _count(
    session: Session, model: type[Conversation] | type[Message] | type[MessageCitation]
) -> int:
    session.rollback()
    return session.scalar(select(func.count()).select_from(model)) or 0


# --- Answers ---


def test_from_pdf_to_saved_answer(asha: ChatStudent, model: FakeModel, session: Session) -> None:
    result = asha.chat_ok()
    # The model got the text of the PDF, best passage first, and nothing about the student.
    assert model.seen == [
        {
            "question": "What is a deadlock?",
            "parts": ["What is a deadlock?"],
            "passages": [
                {"number": 1, "document": "os.pdf", "text": DEADLOCK},
                {"number": 2, "document": "os.pdf", "text": BANANA},
            ],
        }
    ]
    assert result["question"]["role"] == "user"
    assert result["question"]["content"] == "What is a deadlock?"
    assert result["question"]["answer_status"] is None
    assert result["question"]["understood_as"] is None
    assert result["question"]["citations"] == []
    assert result["answer"]["role"] == "assistant"
    assert result["answer"]["content"] == "Processes wait for each other. [1]"
    document_id = asha.client.get("/api/v1/documents", headers=asha.headers).json()["items"][0][
        "id"
    ]
    assert result["answer"]["citations"] == [
        {
            "position": 1,
            "source_type": "documents",
            "document_id": document_id,
            "document_name": "os.pdf",
            "page_number": 1,
            "url": None,
            "title": None,
            "excerpt": DEADLOCK.rstrip("."),
        }
    ]
    assert result["answer"]["answer_status"] == "answered"
    assert result["conversation"]["title"] == "What is a deadlock?"

    opened = asha.call("GET", f"/{result['conversation']['id']}").json()
    assert opened == {
        **result["conversation"],
        "messages": [result["question"], result["answer"]],
    }
    saved = session.scalars(select(Message).where(Message.role == "assistant")).one()
    assert (saved.model, saved.input_tokens, saved.output_tokens) == ("fake-model", 900, 30)
    assert saved.timings_ms is not None
    assert set(saved.timings_ms) == {"understand", "search", "write", "check"}


def test_token_use_is_logged_without_any_text(
    asha: ChatStudent, model: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    asha.chat_ok()
    logs = capsys.readouterr().out
    line = next(line for line in logs.splitlines() if "question_answered" in line)
    assert "900" in line
    assert "30" in line
    for private in ("deadlock", "Processes wait", "os.pdf"):
        assert private not in logs


def test_not_found(asha: ChatStudent, model: FakeModel) -> None:
    model.found = False
    answer = asha.chat_ok("When was the French Revolution?")["answer"]
    assert answer["answer_status"] == "not_found"
    assert answer["content"] == NOT_FOUND_MESSAGE
    assert answer["citations"] == []


def test_an_invented_quote_is_not_an_answer(asha: ChatStudent, model: FakeModel) -> None:
    fake = {"passage": 1, "quote": "The French Revolution began in 1789."}
    model.changes = {"statements": [{"text": "It began in 1789.", "evidence": [fake]}]}
    answer = asha.chat_ok("When was the French Revolution?")["answer"]
    assert (answer["answer_status"], answer["content"]) == ("not_found", NOT_FOUND_MESSAGE)


def test_a_conflict_is_saved_with_both_sources(
    asha: ChatStudent, model: FakeModel, session: Session
) -> None:
    asha.upload("other.pdf", ["In a deadlock, processes wait for the printer in a circle."])
    _process_all(session)
    model.changes = {
        "conflicts": [{"statement": 1, "passage": 2, "quote": "wait for the printer in a circle"}]
    }
    result = asha.chat_ok()
    assert result["answer"]["answer_status"] == "conflict"
    messages = asha.call("GET", f"/{result['conversation']['id']}").json()["messages"]
    names = {c["document_name"] for c in messages[1]["citations"]}
    assert names == {"os.pdf", "other.pdf"}
    assert [c["position"] for c in messages[1]["citations"]] == [1, 2]


def test_partial(asha: ChatStudent, model: FakeModel) -> None:
    model.changes = {
        "parts": ["What is a deadlock?", "Who found it?"],
        "coverage": [{"part": 1, "statements": [1]}],
    }
    answer = asha.chat_ok()["answer"]
    assert answer["answer_status"] == "partial"
    assert answer["content"].endswith("[1]\nNot found in your documents: Who found it?")


# --- Follow-up questions ---


def test_a_follow_up_question(asha: ChatStudent, model: FakeModel) -> None:
    chat_id = asha.chat_ok("Tell me about processes")["conversation"]["id"]
    model.full_question = "What do processes wait for in a deadlock?"
    result = asha.chat_ok("And where?", conversation_id=chat_id)
    assert result["question"]["content"] == "And where?"
    assert result["question"]["understood_as"] == "What do processes wait for in a deadlock?"
    # The chat goes only to the first step. The answer is written from passages alone.
    assert [m["text"] for m in model.understood[1]["earlier_messages"]] == [
        "Tell me about processes",
        "Processes wait for each other. [1]",
    ]
    assert model.seen[1]["question"] == "What do processes wait for in a deadlock?"
    # "And where?" alone would find the bananas in warm countries first.
    assert model.seen[1]["passages"][0]["text"] == DEADLOCK
    # The next question builds on the full version, not on "And where?".
    model.full_question = None
    asha.chat_ok("Since when?", conversation_id=chat_id)
    texts = [m["text"] for m in model.understood[2]["earlier_messages"]]
    assert texts[2] == "What do processes wait for in a deadlock?"


def test_only_the_end_of_the_chat_is_sent(asha: ChatStudent, model: FakeModel) -> None:
    model.answer = "x" * 3000
    chat_id = asha.chat_ok("Question 0?")["conversation"]["id"]
    for n in range(1, 5):
        asha.chat_ok(f"Question {n}?", conversation_id=chat_id)
    sent = model.understood[-1]["earlier_messages"]
    assert [m["text"] for m in sent[::2]] == ["Question 1?", "Question 2?", "Question 3?"]
    assert [m["text"] for m in sent[1::2]] == ["x" * 1000] * 3


# --- Deleted and renamed documents ---


def test_citations_after_the_document_is_gone(asha: ChatStudent, model: FakeModel) -> None:
    result = asha.chat_ok()
    before = result["answer"]["citations"][0]
    url = f"/api/v1/documents/{before['document_id']}"
    assert asha.client.delete(url, headers=asha.headers).status_code == 204
    messages = asha.call("GET", f"/{result['conversation']['id']}").json()["messages"]
    assert messages[1]["citations"] == [{**before, "document_id": None, "excerpt": None}]


def test_document_deleted_while_the_answer_is_written(asha: ChatStudent, model: FakeModel) -> None:
    items = asha.client.get("/api/v1/documents", headers=asha.headers).json()["items"]
    url = f"/api/v1/documents/{items[0]['id']}"
    model.before_writing = lambda: asha.client.delete(url, headers=asha.headers)
    citation = asha.chat_ok()["answer"]["citations"][0]
    assert (citation["document_id"], citation["document_name"]) == (None, "os.pdf")
    assert citation["excerpt"] is None


def test_the_only_document_is_deleted_before_the_search(
    asha: ChatStudent, model: FakeModel, session: Session
) -> None:
    items = asha.client.get("/api/v1/documents", headers=asha.headers).json()["items"]
    url = f"/api/v1/documents/{items[0]['id']}"
    model.before_reply = lambda: asha.client.delete(url, headers=asha.headers)
    response = asha.chat()
    # "Answer not found" would be wrong: there was nothing to look in.
    assert (response.status_code, response.json()["error"]["code"]) == (409, "NO_DOCUMENTS")
    assert model.seen == []
    assert _count(session, Message) == 0


def test_a_deletion_waits_for_an_answer_that_is_being_saved(
    asha: ChatStudent, model: FakeModel, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without the lock, a quote could be saved after the erasing and stay forever."""
    url = f"/api/v1/documents/{session.scalars(select(Document.id)).one()}"
    session.rollback()
    deletions: list[Future[Any]] = []
    lock_existing = documents.lock_existing

    def delete_right_after_the_lock(*args: Any) -> set[uuid.UUID]:
        found = lock_existing(*args)
        deletion = pool.submit(asha.client.delete, url, headers=asha.headers)
        with pytest.raises(TimeoutError):
            deletion.result(timeout=1)  # Still waiting.
        deletions.append(deletion)
        return found

    monkeypatch.setattr(documents, "lock_existing", delete_right_after_the_lock)
    with ThreadPoolExecutor(1) as pool:
        # The reply can already show the citation without its quote: both orders are right.
        assert len(asha.chat_ok()["answer"]["citations"]) == 1
    assert len(deletions) == 1
    assert deletions[0].result().status_code == 204
    session.rollback()
    saved = session.scalars(select(MessageCitation)).one()
    assert (saved.document_id, saved.excerpt, saved.page_number) == (None, None, 1)


def test_only_a_few_passages_are_sent(
    client: TestClient, model: FakeModel, session: Session
) -> None:
    student = ChatStudent(client)
    student.upload("long.pdf", [f"Page about topic number {n}." for n in range(12)])
    _process_all(session)
    student.chat_ok()
    assert len(model.seen[0]["passages"]) == 8


def test_a_sentence_that_continues_on_the_next_page(
    client: TestClient, session: Session, model: FakeModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "answer_passages", 1)
    left = "Paging is simple. A page table translates"
    right = "virtual addresses into physical ones."
    student = ChatStudent(client)
    student.upload("os.pdf", [BANANA, left, right, BANANA])
    _process_all(session)
    evidence = [{"passage": 1, "quote": left}, {"passage": 2, "quote": right}]
    model.changes["statements"] = [{"text": "It translates addresses.", "evidence": evidence}]

    answer = student.chat_ok("What does a page table do?")["answer"]

    # The search may return one passage only. The other half came with it.
    assert [p["text"] for p in model.seen[0]["passages"]] == [left, right]
    # Each half keeps its own page.
    assert answer["content"] == "It translates addresses. [1][2]"
    assert [(c["page_number"], c["excerpt"]) for c in answer["citations"]] == [
        (2, left),
        (3, right.rstrip(".")),
    ]


def test_no_database_connection_is_held_while_the_model_writes(
    asha: ChatStudent, model: FakeModel
) -> None:
    """Otherwise 15 waiting students would block the whole app."""
    in_use = []
    model.before_reply = lambda: in_use.append(get_engine().pool.checkedout())  # type: ignore[attr-defined]
    asha.chat_ok()
    first = asha.chat_ok()["conversation"]["id"]
    asha.chat_ok(conversation_id=first)
    assert in_use == [0] * 9  # Three questions with three calls each.


# --- Nothing to search, or no answer possible ---


def test_without_documents(client: TestClient, model: FakeModel, session: Session) -> None:
    student = ChatStudent(client)
    assert student.chat().json()["error"]["code"] == "NO_DOCUMENTS"
    student.upload("waiting.pdf", ["Not processed yet."])
    response = student.chat()
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NO_DOCUMENTS"
    assert model.understood == []  # Nothing was paid for.
    assert _count(session, Conversation) == 0


def test_documents_of_others_do_not_count_as_yours(
    asha: ChatStudent, client: TestClient, model: FakeModel
) -> None:
    ravi = ChatStudent(client, "ravi@example.com")
    assert ravi.chat().json()["error"]["code"] == "NO_DOCUMENTS"
    assert model.understood == []  # Nothing was paid for.


def test_a_broken_model_is_an_error_and_never_not_found(
    asha: ChatStudent, model: FakeModel, session: Session
) -> None:
    existing = asha.chat_ok()["conversation"]["id"]
    for step, options in itertools.product(
        ("understand", "write", "check"), ({}, {"conversation_id": existing})
    ):
        model.fail_at = step
        response = asha.chat(**options)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "ANSWER_UNAVAILABLE"
        assert NOT_FOUND_MESSAGE not in response.text
    # No half-finished chat is left behind.
    assert _count(session, Conversation) == 1
    assert _count(session, Message) == 2


def test_without_a_key(asha: ChatStudent) -> None:
    response = asha.chat()
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ANSWERS_NOT_CONFIGURED"
    assert asha.ask("What is a deadlock?").status_code == 200  # Search still works.


# --- Privacy ---


def test_answers_use_only_your_own_documents(
    asha: ChatStudent, client: TestClient, model: FakeModel, session: Session
) -> None:
    ravi = ChatStudent(client, "ravi@example.com")
    ravi.upload("cooking.pdf", ["Boil the rice for twelve minutes."])
    _process_all(session)
    ravi.chat_ok()
    assert [p["document"] for p in model.seen[0]["passages"]] == ["cooking.pdf"]


def test_selected_documents(asha: ChatStudent, model: FakeModel, session: Session) -> None:
    fruit = asha.upload("fruit.pdf", [BANANA])
    _process_all(session)
    asha.chat_ok(document_ids=[fruit])
    assert [p["document"] for p in model.seen[0]["passages"]] == ["fruit.pdf"]
    response = asha.chat(document_ids=[fruit, str(uuid.uuid4())])
    assert response.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"
    assert len(model.understood) == 1


def test_another_students_chat_does_not_exist_for_you(
    asha: ChatStudent, client: TestClient, model: FakeModel, session: Session
) -> None:
    mine = asha.chat_ok()["conversation"]["id"]
    ravi = ChatStudent(client, "ravi@example.com")
    ravi.upload("cooking.pdf", ["Boil the rice for twelve minutes."])
    _process_all(session)
    for conversation_id in (mine, str(uuid.uuid4())):
        for response in (
            ravi.call("GET", f"/{conversation_id}"),
            ravi.call("PATCH", f"/{conversation_id}", json={"title": "Stolen"}),
            ravi.call("DELETE", f"/{conversation_id}"),
            ravi.chat(conversation_id=conversation_id),
        ):
            assert response.status_code == 404
            assert response.json()["error"]["code"] == "CONVERSATION_NOT_FOUND"
    assert ravi.call("GET").json() == {"items": [], "total": 0}
    assert len(model.understood) == 1  # Ravi's question was refused before anything was paid for.
    opened = asha.call("GET", f"/{mine}").json()
    assert opened["title"] == "What is a deadlock?"
    assert len(opened["messages"]) == 2


def test_the_queries_themselves_check_the_owner(
    asha: ChatStudent, model: FakeModel, session: Session
) -> None:
    mine = uuid.UUID(asha.chat_ok()["conversation"]["id"])
    owner = session.scalars(select(Conversation.user_id)).one()
    assert len(chat.list_messages(session, owner, mine)) == 2
    assert chat.list_messages(session, uuid.uuid4(), mine) == []
    assert len(conversations.last_document_messages(session, owner, mine, limit=6)) == 2
    assert conversations.last_document_messages(session, uuid.uuid4(), mine, limit=6) == []
    document_id = session.scalars(select(Document.id)).one()
    assert documents.lock_existing(session, owner, [document_id]) == {document_id}
    assert documents.lock_existing(session, uuid.uuid4(), [document_id]) == set()


def test_login_is_needed(client: TestClient, model: FakeModel) -> None:
    some_id = uuid.uuid4()
    assert client.post("/api/v1/chat", json={"question": "DNS?"}).status_code == 401
    assert client.get("/api/v1/conversations").status_code == 401
    for method in ("GET", "PATCH", "DELETE"):
        response = client.request(method, f"/api/v1/conversations/{some_id}", json={"title": "x"})
        assert response.status_code == 401


# --- Conversations ---


def test_continue_a_chat(asha: ChatStudent, model: FakeModel) -> None:
    first = asha.chat_ok("What is a deadlock?")
    chat_id = first["conversation"]["id"]
    second = asha.chat_ok("Where do bananas grow?", conversation_id=chat_id)
    assert second["conversation"]["id"] == chat_id
    assert second["conversation"]["title"] == "What is a deadlock?"
    assert second["conversation"]["updated_at"] > first["conversation"]["updated_at"]
    messages = asha.call("GET", f"/{chat_id}").json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"] * 2
    assert messages[2]["content"] == "Where do bananas grow?"
    # Earlier answers are never given to the model as if they were evidence.
    assert set(model.seen[1]) == {"question", "parts", "passages"}
    assert "Processes wait for each other." not in json.dumps(model.seen[1])


def test_list_is_sorted_by_last_use(asha: ChatStudent, model: FakeModel) -> None:
    ids = [asha.chat_ok(f"Question number {n}?")["conversation"]["id"] for n in range(3)]
    asha.chat_ok(conversation_id=ids[0])
    page = asha.call("GET", "?limit=2").json()
    assert page["total"] == 3
    assert [item["id"] for item in page["items"]] == [ids[0], ids[2]]
    rest = asha.call("GET", "?limit=2&offset=2").json()
    assert [item["id"] for item in rest["items"]] == [ids[1]]


def test_rename_and_delete(asha: ChatStudent, model: FakeModel, session: Session) -> None:
    path = f"/{asha.chat_ok()['conversation']['id']}"
    keep = asha.chat_ok()["conversation"]["id"]
    assert asha.call("PATCH", path, json={"title": "  Exam 1 "}).json()["title"] == "Exam 1"
    for bad in ("", "  ", "x" * 101, "a\u202eb"):
        assert asha.call("PATCH", path, json={"title": bad}).status_code == 422
    assert asha.call("GET", path).json()["title"] == "Exam 1"
    assert asha.call("DELETE", path).status_code == 204
    assert asha.call("GET", path).status_code == 404
    assert _count(session, Message) == 2  # The messages of the deleted chat are gone too.
    assert _count(session, MessageCitation) == 1
    assert asha.call("GET", f"/{keep}").status_code == 200


@pytest.mark.parametrize(
    ("question", "title"),
    [
        ("  What is\n\ta deadlock? ", "What is a deadlock?"),
        ("word " * 50, "word " * 19 + "word…"),
        ("x" * 300, "x" * 100),
        ("a\u202eb c", "a b c"),
        ("\u200b\u200b", "New chat"),
    ],
)
def test_titles(asha: ChatStudent, model: FakeModel, question: str, title: str) -> None:
    result = asha.chat_ok(question)
    assert result["conversation"]["title"] == title
    assert result["question"]["content"] == question.strip()


def test_questions_at_the_same_moment_stay_in_pairs(
    asha: ChatStudent, model: FakeModel, session: Session
) -> None:
    chat_id = asha.chat_ok()["conversation"]["id"]
    together = threading.Barrier(5, timeout=20)
    model.before_reply = together.wait
    with ThreadPoolExecutor(5) as pool:
        questions = [f"Question {n}?" for n in range(5)]
        replies = list(pool.map(lambda q: asha.chat(q, conversation_id=chat_id), questions))
    assert [reply.status_code for reply in replies] == [200] * 5
    messages = asha.call("GET", f"/{chat_id}").json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"] * 6
    by_question = {r.json()["question"]["id"]: r.json()["answer"]["id"] for r in replies}
    for asked, answered in zip(messages[2::2], messages[3::2], strict=True):
        assert by_question[asked["id"]] == answered["id"]


def test_chat_deleted_while_the_answer_is_written(
    asha: ChatStudent, model: FakeModel, session: Session
) -> None:
    chat_id = asha.chat_ok()["conversation"]["id"]

    def delete_it() -> None:
        with Session(get_engine()) as other:
            other.execute(delete(Conversation))
            other.commit()

    model.before_reply = delete_it
    response = asha.chat(conversation_id=chat_id)
    assert response.status_code == 404
    assert _count(session, Conversation) == 0


def test_a_full_chat(
    asha: ChatStudent, model: FakeModel, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chat, "MAX_MESSAGES", 4)
    chat_id = asha.chat_ok()["conversation"]["id"]
    asha.chat_ok(conversation_id=chat_id)
    response = asha.chat(conversation_id=chat_id)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONVERSATION_FULL"
    assert len(model.understood) == 2  # Refused before anything was paid for.


def test_the_limit_holds_for_questions_at_the_same_moment(
    asha: ChatStudent, model: FakeModel, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chat, "MAX_MESSAGES", 4)
    chat_id = asha.chat_ok()["conversation"]["id"]
    model.before_reply = threading.Barrier(3, timeout=20).wait
    with ThreadPoolExecutor(3) as pool:
        codes = list(pool.map(lambda _: asha.chat(conversation_id=chat_id).status_code, range(3)))
    assert sorted(codes) == [200, 409, 409]
    assert _count(session, Message) == 4


# --- Bad requests ---


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"question": "    "},
        {"question": " x\u0000 "},
        {"question": "\u0000\u0000"},
        {"question": "x" * 1001},
        {"question": "DNS?", "document_ids": []},
        {"question": "DNS?", "conversation_id": "1"},
        {"question": "DNS?", "mode": "web_only"},  # Documents always come first.
        {"question": "DNS?", "web_search": True},
    ],
)
def test_bad_requests(client: TestClient, model: FakeModel, body: dict[str, Any]) -> None:
    register(client)
    headers = bearer(login(client))
    assert client.post("/api/v1/chat", headers=headers, json=body).status_code == 422


def test_unusual_characters_can_be_saved(asha: ChatStudent, model: FakeModel) -> None:
    model.answer = "null \u0000 and 🙂 और"
    result = asha.chat_ok("'; DROP TABLE messages; -- \u0000 🙂 क्या?")
    assert result["question"]["content"] == "'; DROP TABLE messages; --  🙂 क्या?"
    assert result["answer"]["content"] == "null and 🙂 और [1]"


@pytest.mark.parametrize("name", ["CHAT_PER_MINUTE", "CHAT_PER_DAY"])
def test_rate_limits(
    asha: ChatStudent, model: FakeModel, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.setattr(chat_api, name, RateLimit("test", 1, 60))
    assert asha.chat().status_code == 200
    assert asha.chat().status_code == 429
    assert len(model.seen) == 1


# --- Rules inside the database ---


@pytest.mark.parametrize(
    "changes",
    [
        {"role": "system"},
        {"answer_status": "maybe"},
        {"answer_status": None},
        {"role": "user"},
        {"position": 1},
        {"position": 0},
        {"understood_as": "Only questions have this."},
    ],
)
def test_the_database_refuses_nonsense(
    asha: ChatStudent, model: FakeModel, session: Session, changes: dict[str, Any]
) -> None:
    asha.chat_ok()
    with pytest.raises(IntegrityError):
        session.execute(update(Message).where(Message.role == "assistant").values(**changes))
    session.rollback()
