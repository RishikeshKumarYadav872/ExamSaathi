"""Search with the real model, real PostgreSQL and real PDFs."""

import uuid
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select, text, update
from sqlalchemy.orm import Session

from app.api.v1 import search as search_api
from app.core.config import get_settings
from app.core.database import get_engine
from app.core.rate_limit import RateLimit
from app.models import Document, DocumentChunk, ProcessingJob
from app.providers import embeddings, reranker
from app.repositories import chunks as chunks_repository
from app.services import processing
from tests.integration.conftest import bearer, login, register
from tests.pdf_files import make_pdf

pytestmark = pytest.mark.integration

URL = "/api/v1/search"

BOOKS = {
    "databases.pdf": [
        "Normalization splits a table into smaller tables\nso that each fact is stored only once.",
        "A transaction is atomic: either all of its changes\nare saved, or none of them.",
        "A B-tree index finds rows without reading the whole\ntable, but it makes writing slower.",
        "A foreign key makes sure that a value also exists\nin the other table it points to.",
    ],
    "operating-systems.pdf": [
        "In a deadlock, processes wait for each other in a\ncircle, so none of them can continue.",
        "Virtual memory lets a program use more memory\nthan the computer has, by using the disk.",
        "Round robin scheduling gives every process\na small slice of time, one after another.",
        "Threads of one process share its memory, while\nprocesses are separated from each other.",
    ],
    "networks.pdf": [
        "TCP numbers its segments and sends lost ones\nagain, so data arrives complete and sorted.",
        "DNS translates a name such as example.com into the\nIP address of a server.",
        "A router forwards packets between networks by\nlooking at the destination address.",
        "TLS encrypts the connection, so nobody in between\ncan read the messages.",
    ],
}
# Asked in other words than the book uses.
QUESTIONS = [
    ("How do I avoid duplicate data in my schema?", "databases", 1),
    ("What happens if a bank transfer fails halfway?", "databases", 2),
    ("How can I speed up a slow SELECT query?", "databases", 3),
    ("What keeps references between tables valid?", "databases", 4),
    ("Why do two programs freeze when each needs what the other holds?", "operating-systems", 1),
    ("What does the system do when RAM is full?", "operating-systems", 2),
    ("How does the CPU share its time fairly?", "operating-systems", 3),
    ("What is the difference between a thread and a process?", "operating-systems", 4),
    ("Which protocol guarantees reliable delivery?", "networks", 1),
    ("How does a browser find the server for a website name?", "networks", 2),
    ("Which device connects different networks?", "networks", 3),
    ("How is my password protected on public Wi-Fi?", "networks", 4),
]


class Student:
    def __init__(self, client: TestClient, email: str = "asha@example.com") -> None:
        register(client, email)
        self.client = client
        self.headers = bearer(login(client, email))

    def upload(self, name: str, pages: list[str]) -> str:
        files = {"file": (name, make_pdf(pages), "application/pdf")}
        url = "/api/v1/documents/upload"
        response = self.client.post(url, headers=self.headers, files=files)
        assert response.status_code == 202, response.text
        return str(response.json()["id"])

    def ask(self, question: str, **options: Any) -> Any:
        body = {"question": question, **options}
        return self.client.post(URL, headers=self.headers, json=body)

    def results(self, question: str, **options: Any) -> list[dict[str, Any]]:
        response = self.ask(question, **options)
        assert response.status_code == 200, response.text
        items: list[dict[str, Any]] = response.json()["items"]
        return items


def _process_all(session: Session) -> None:
    session.rollback()
    waiting = select(ProcessingJob.id).where(ProcessingJob.status == "pending")
    for job_id in session.scalars(waiting).all():
        processing.process(job_id)
    session.rollback()


def _library(client: TestClient, session: Session) -> tuple[Student, dict[str, str]]:
    student = Student(client)
    ids = {name: student.upload(name, pages) for name, pages in BOOKS.items()}
    _process_all(session)
    return student, ids


# Measured when this test was written. These questions avoid the words of the books on purpose,
# so keyword search cannot help here and even does a little harm: "data" also fits other pages.
# The reranker repairs that.
@pytest.mark.parametrize(
    ("keywords", "candidates", "worst", "first"),
    [(False, 0, 3, 9), (True, 0, 4, 8), (True, 10, 2, 10)],
)
def test_known_questions_find_the_right_page(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
    keywords: bool,
    candidates: int,
    worst: int,
    first: int,
) -> None:
    monkeypatch.setattr(get_settings(), "keyword_search", keywords)
    monkeypatch.setattr(get_settings(), "rerank_candidates", candidates)
    student, _ = _library(client, session)
    places = []
    for question, book, page in QUESTIONS:
        found = [(r["document_name"], r["page_number"]) for r in student.results(question)]
        places.append(found.index((f"{book}.pdf", page)) + 1)
    # It must not get worse.
    assert max(places) <= worst, places
    assert places.count(1) >= first, places


def test_a_result_has_everything_a_citation_needs(client: TestClient, session: Session) -> None:
    student, ids = _library(client, session)
    results = student.results("What is a deadlock?", limit=3)
    assert len(results) == 3
    first = results[0]
    similarity = first.pop("similarity")
    assert first == {
        "document_id": ids["operating-systems.pdf"],
        "document_name": "operating-systems.pdf",
        "page_number": 1,
        "content": BOOKS["operating-systems.pdf"][0],
    }
    assert 0.5 < similarity <= 1


def test_similarity_is_the_real_cosine(client: TestClient, session: Session) -> None:
    student, _ = _library(client, session)
    question = "What is a deadlock?"
    best = student.results(question, limit=1)[0]
    expected = embeddings.embed_passages([best["content"]])[0] @ embeddings.embed_query(question)
    assert best["similarity"] == pytest.approx(float(expected), abs=1e-3)


# --- Keyword search ---

MANUAL = [
    f"Error E-{number}: the {part} is not connected. Check it and start the device again."
    for number, part in [(61, "fan"), (67, "lamp"), (71, "pump"), (76, "probe"), (17, "motor")]
]


def test_an_exact_code_is_found(client: TestClient, session: Session) -> None:
    """These sentences mean almost the same. Only the exact words can tell them apart.

    First in the keyword list can still be a little lower in the end, because the search by
    meaning and the reranker cannot read codes."""
    student = Student(client)
    student.upload("manual.pdf", MANUAL)
    _process_all(session)
    for page, text_ in enumerate(MANUAL, start=1):
        code = text_.split(":")[0].removeprefix("Error E-")
        results = student.results(f"What does E{code} mean?")
        assert page in [result["page_number"] for result in results[:3]], code


def test_keyword_search_can_be_switched_off(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    student, _ = _library(client, session)
    monkeypatch.setattr(get_settings(), "keyword_search", False)
    monkeypatch.setattr(get_settings(), "rerank_candidates", 0)
    monkeypatch.setattr(chunks_repository, "count_words", None)  # It is not even called.
    results = student.results("How does the CPU share its time fairly?")
    values = [result["similarity"] for result in results]
    assert values == sorted(values, reverse=True)


def test_asking_for_fewer_results_gives_the_same_first_ones(
    client: TestClient, session: Session
) -> None:
    """The reranker must read all its candidates, even if the student wants only one result."""
    student, _ = _library(client, session)
    for question, _, _ in QUESTIONS:
        assert student.results(question, limit=1) == student.results(question, limit=10)[:1]


def test_no_database_connection_is_held_while_a_model_works(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    student, _ = _library(client, session)
    in_use = []

    def watch(model: Any, name: str) -> None:
        real = getattr(model, name)

        def watched(*args: Any) -> Any:
            in_use.append((name, get_engine().pool.checkedout()))  # type: ignore[attr-defined]
            return real(*args)

        monkeypatch.setattr(model, name, watched)

    watch(embeddings, "embed_query")
    watch(reranker, "score")
    assert len(student.results("What is DNS?", limit=30)) == 12  # More than are reranked.
    assert in_use == [("embed_query", 0), ("score", 0)]


def test_words_are_counted_in_the_selected_documents_only(
    client: TestClient, session: Session
) -> None:
    student, ids = _library(client, session)
    user_id = session.scalars(select(Document.user_id)).first()
    assert user_id is not None

    def count(words: set[str], names: list[str] | None) -> list[tuple[str, int]]:
        selected = None if names is None else [uuid.UUID(ids[name]) for name in names]
        found = chunks_repository.count_words(session, user_id, words, document_ids=selected)
        return sorted((match.word, match.times) for match in found)

    # Words are stored without their ending: "table" and "tables" are "tabl".
    assert count({"tabl", "dns"}, None) == [("dns", 1), ("tabl", 1), ("tabl", 1), ("tabl", 2)]
    assert count({"tabl", "dns"}, ["networks.pdf"]) == [("dns", 1)]
    assert count({"tabl"}, ["networks.pdf"]) == []
    assert count(set(), None) == []
    lengths = list(session.scalars(select(DocumentChunk.token_count)))
    total, average = chunks_repository.count_and_average_length(session, user_id, document_ids=None)
    assert total == 12
    assert average == pytest.approx(sum(lengths) / 12)
    only = [uuid.UUID(ids["networks.pdf"])]
    assert chunks_repository.count_and_average_length(session, user_id, document_ids=only)[0] == 4


# --- Only your own documents ---


def test_you_never_see_another_students_text(client: TestClient, session: Session) -> None:
    _library(client, session)
    ravi = Student(client, "ravi@example.com")
    assert ravi.results("What is a deadlock?") == []
    own = ravi.upload("cooking.pdf", ["Boil the rice for twelve minutes in salted water."])
    _process_all(session)
    results = ravi.results("What is a deadlock?")
    assert [r["document_id"] for r in results] == [own]


def test_selecting_another_students_document(client: TestClient, session: Session) -> None:
    _, ids = _library(client, session)
    ravi = Student(client, "ravi@example.com")
    own = ravi.upload("cooking.pdf", ["Boil the rice for twelve minutes in salted water."])
    _process_all(session)
    for stolen in (ids["networks.pdf"], str(uuid.uuid4())):
        response = ravi.ask("What is DNS?", document_ids=[own, stolen])
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"


def test_the_search_query_itself_checks_the_owner(client: TestClient, session: Session) -> None:
    _, ids = _library(client, session)
    selected = [uuid.UUID(value) for value in ids.values()]
    vector = embeddings.embed_query("What is DNS?")
    stranger = uuid.uuid4()
    only = {"document_ids": selected}
    assert chunks_repository.nearest(session, stranger, vector, **only, limit=5) == []
    assert chunks_repository.count_words(session, stranger, {"dns"}, **only) == []
    assert chunks_repository.count_and_average_length(session, stranger, **only) == (0, 0)
    everything = list(session.scalars(select(DocumentChunk.id)))
    assert len(everything) == 12
    assert chunks_repository.load_hits(session, stranger, vector, everything) == []
    places = [(document_id, 0) for document_id in selected]
    assert chunks_repository.load_at(session, stranger, places) == {}
    owner = session.scalars(select(Document.user_id)).first()
    assert owner is not None
    assert set(chunks_repository.load_at(session, owner, places)) == set(places)


def test_a_few_chunks_are_found_among_many_of_others(client: TestClient, session: Session) -> None:
    """The classic trap: an approximate index looks at everyone's nearest chunks first and
    removes other students' chunks afterwards. Then almost nothing is left."""
    student, _ = _library(client, session)
    ravi = Student(client, "ravi@example.com")
    ravi.upload("notes.pdf", ["All about deadlocks and more."])
    _process_all(session)
    other = session.scalars(select(Document).where(Document.display_name == "notes.pdf")).one()
    question = "What is a deadlock?"
    rng = np.random.default_rng(1)
    # 5,000 chunks that are all closer to the question than any chunk of our student.
    near = embeddings.embed_query(question) + rng.normal(0, 0.005, (5000, embeddings.DIMENSIONS))
    session.execute(
        insert(DocumentChunk),
        [
            {
                "document_id": other.id,
                "user_id": other.user_id,
                "page_number": 1,
                "chunk_index": index,
                "content": "x",
                "token_count": 1,
                "embedding": vector,
                "embedding_model": embeddings.MODEL_NAME,
                "words": ["deadlock"],
            }
            for index, vector in enumerate(near, start=10)
        ],
    )
    session.execute(text("ANALYZE document_chunks"))  # So PostgreSQL plans with real numbers.
    session.commit()
    results = student.results(question, limit=12)
    assert len(results) == 12  # All of this student's chunks.
    assert results[0]["page_number"] == 1


# --- Selecting documents ---


def test_search_only_in_selected_documents(client: TestClient, session: Session) -> None:
    student, ids = _library(client, session)
    selected = [ids["databases.pdf"], ids["networks.pdf"]]
    results = student.results("What is a deadlock?", document_ids=selected, limit=30)
    assert len(results) == 8
    assert {r["document_id"] for r in results} == set(selected)
    # The same document twice is not an error.
    assert len(student.results("deadlock", document_ids=[selected[0]] * 2, limit=30)) == 4


def test_a_selected_document_must_be_ready(client: TestClient, session: Session) -> None:
    student, ids = _library(client, session)
    waiting = student.upload("new.pdf", ["Not processed yet, so it cannot be searched."])
    response = student.ask("What is DNS?", document_ids=[ids["networks.pdf"], waiting])
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DOCUMENT_NOT_READY"
    assert len(student.results("What is DNS?")) == 10  # Searching everything still works.


def test_vectors_of_another_model_are_ignored(client: TestClient, session: Session) -> None:
    student, _ = _library(client, session)
    session.execute(update(DocumentChunk).values(embedding_model="some-older-model"))
    session.commit()
    assert student.results("What is DNS?") == []


# --- Bad requests ---


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"question": "  "},
        {"question": "x" * 1001},
        {"question": "DNS?", "document_ids": []},
        {"question": "DNS?", "document_ids": ["1"]},
        {"question": "DNS?", "limit": 31},
        {"question": "DNS?", "user_id": str(uuid.uuid4())},
    ],
)
def test_bad_requests(client: TestClient, body: dict[str, Any]) -> None:
    student = Student(client)
    response = client.post(URL, headers=student.headers, json=body)
    assert response.status_code == 422


def test_unusual_characters_are_no_problem(client: TestClient, session: Session) -> None:
    student, _ = _library(client, session)
    for question in ("'; DROP TABLE users; --", "नॉर्मलाइज़ेशन क्या है?", "\u0000 null", "🙂🙂"):
        assert len(student.results(question)) == 10


def test_login_is_needed(client: TestClient) -> None:
    assert client.post(URL, json={"question": "DNS?"}).status_code == 401


def test_rate_limit(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(search_api, "SEARCH_PER_USER", RateLimit("test", 1, 60))
    student = Student(client)
    assert student.ask("What is DNS?").status_code == 200
    assert student.ask("What is DNS?").status_code == 429
