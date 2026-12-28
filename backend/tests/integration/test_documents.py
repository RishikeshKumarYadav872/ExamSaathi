"""Uploading and managing documents, with real PostgreSQL, Redis and files."""

import io
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1 import documents as documents_api
from app.core.config import get_settings
from app.core.database import get_engine
from app.core.errors import AppError
from app.core.rate_limit import RateLimit
from app.ingestion import pdf_reader
from app.models import Document, User
from app.providers.storage import get_storage
from app.repositories import documents as documents_repository
from app.services import documents
from tests.conftest import TEST_STORAGE
from tests.integration.conftest import bearer, login, register
from tests.pdf_files import make_pdf

pytestmark = pytest.mark.integration

URL = "/api/v1/documents"
PDF = make_pdf(["Normalization reduces redundancy", "Second page"])


def _headers(client: TestClient, email: str = "asha@example.com") -> dict[str, str]:
    register(client, email)
    return bearer(login(client, email))


def _upload(
    client: TestClient, headers: dict[str, str], content: bytes = PDF, name: str = "notes.pdf"
) -> Any:
    files = {"file": (name, content, "application/pdf")}
    return client.post(f"{URL}/upload", headers=headers, files=files)


def _stored_files() -> list[Path]:
    return [path for path in Path(TEST_STORAGE.name).rglob("*") if path.is_file()]


def _count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(Document)) or 0


# --- Upload ---


def test_upload_and_view(client: TestClient) -> None:
    headers = _headers(client)
    response = _upload(client, headers)
    assert response.status_code == 202, response.text
    created = response.json()
    assert set(created) == {
        "id",
        "display_name",
        "size_bytes",
        "mime_type",
        "page_count",
        "status",
        "error_code",
        "error_message",
        "pages_with_text",
        "created_at",
    }
    assert created["display_name"] == "notes.pdf"
    assert created["size_bytes"] == len(PDF)
    assert created["page_count"] == 2
    assert created["status"] == "pending"
    assert client.get(f"{URL}/{created['id']}", headers=headers).json() == created
    assert client.get(URL, headers=headers).json() == {"items": [created], "total": 1}
    assert [path.read_bytes() for path in _stored_files()] == [PDF]


@pytest.mark.parametrize(
    ("content", "status", "code"),
    [
        (b"", 422, "FILE_EMPTY"),
        (b"<html><script>alert(1)</script></html>", 415, "NOT_A_PDF"),
        (b"MZ" + b"\x00" * 2000 + b"%PDF-1.4", 415, "NOT_A_PDF"),
        (PDF[:200], 422, "PDF_UNREADABLE"),
        (make_pdf(["x"], encrypted=True), 422, "PDF_PASSWORD_PROTECTED"),
    ],
    ids=["empty", "web-page", "late-marker", "damaged", "password"],
)
def test_bad_files_are_refused_and_not_kept(
    client: TestClient, session: Session, content: bytes, status: int, code: str
) -> None:
    response = _upload(client, _headers(client), content)
    assert (response.status_code, response.json()["error"]["code"]) == (status, code)
    assert _count(session) == 0
    assert _stored_files() == []


def test_request_without_a_file(client: TestClient) -> None:
    headers = _headers(client)
    response = client.post(f"{URL}/upload", headers=headers)
    assert (response.status_code, response.json()["error"]["code"]) == (422, "FILE_MISSING")
    two = [("file", ("a.pdf", PDF)), ("file", ("b.pdf", PDF))]
    assert client.post(f"{URL}/upload", headers=headers, files=two).status_code == 400


@pytest.mark.parametrize(
    ("setting", "value", "status", "code"),
    [
        ("max_upload_bytes", 100, 413, "FILE_TOO_LARGE"),
        ("max_pdf_pages", 1, 422, "TOO_MANY_PAGES"),
    ],
)
def test_size_limits(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    setting: str,
    value: int,
    status: int,
    code: str,
) -> None:
    monkeypatch.setattr(get_settings(), setting, value)
    response = _upload(client, _headers(client))
    assert (response.status_code, response.json()["error"]["code"]) == (status, code)
    assert _stored_files() == []


def test_upload_rate_limit(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    rule = RateLimit("upload-user", limit=1, window_seconds=60)
    monkeypatch.setattr(documents_api, "UPLOAD_PER_USER", rule)
    asha = _headers(client)
    ravi = _headers(client, "ravi@example.com")
    assert _upload(client, asha).status_code == 202
    assert _upload(client, asha, make_pdf(["Other"])).status_code == 429
    assert _upload(client, ravi).status_code == 202


def test_harmful_file_name_is_only_a_label(client: TestClient) -> None:
    response = _upload(client, _headers(client), name="../../../evil.pdf")
    assert response.json()["display_name"] == "evil.pdf"
    [stored] = _stored_files()
    assert "evil" not in str(stored)


# --- Duplicates and limits ---


def test_same_file_again_points_to_the_first_one(client: TestClient) -> None:
    headers = _headers(client)
    first = _upload(client, headers).json()
    response = _upload(client, headers, name="other name.pdf")
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "DUPLICATE_DOCUMENT"
    assert error["details"] == {"document_id": first["id"]}
    assert len(_stored_files()) == 1


def test_two_students_can_have_the_same_file(client: TestClient) -> None:
    asha = _headers(client)
    ravi = _headers(client, "ravi@example.com")
    first, second = _upload(client, asha), _upload(client, ravi)
    assert (first.status_code, second.status_code) == (202, 202)
    # Deleting one copy must not break the other.
    client.delete(f"{URL}/{first.json()['id']}", headers=asha)
    response = client.get(f"{URL}/{second.json()['id']}/file", headers=ravi)
    assert response.content == PDF


def _upload_together(session: Session, files: list[bytes]) -> list[str]:
    """Upload all files at the same moment. Returns "ok" or the error code for each."""
    user_id = session.scalars(select(User.id)).one()

    def attempt(content: bytes) -> str:
        with Session(get_engine(), expire_on_commit=False) as own_session:
            try:
                documents.upload(own_session, user_id, "x.pdf", io.BytesIO(content))
            except AppError as exc:
                return exc.code
            return "ok"

    with ThreadPoolExecutor(len(files)) as pool:
        return sorted(pool.map(attempt, files))


def test_same_file_twice_at_the_same_moment(client: TestClient, session: Session) -> None:
    register(client)
    assert _upload_together(session, [PDF] * 4) == ["DUPLICATE_DOCUMENT"] * 3 + ["ok"]
    assert _count(session) == 1
    assert len(_stored_files()) == 1


def test_document_limit_holds_for_uploads_at_the_same_moment(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_count = documents_repository.count

    def slow_count(*args: Any) -> int:
        result = real_count(*args)
        time.sleep(0.3)  # Time for the others to count too, unless the lock stops them.
        return result

    monkeypatch.setattr(documents_repository, "count", slow_count)
    # The real check runs only two files at a time, so uploads would not really overlap.
    monkeypatch.setattr(pdf_reader, "count_pages", lambda _: 1)
    monkeypatch.setattr(get_settings(), "max_documents_per_user", 2)
    register(client)
    results = _upload_together(session, [make_pdf([f"File {i}"]) for i in range(5)])
    assert results == ["DOCUMENT_LIMIT_REACHED"] * 3 + ["ok"] * 2
    assert _count(session) == 2
    assert len(_stored_files()) == 2


def test_failed_database_write_removes_the_file(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object) -> None:
        raise RuntimeError("database is gone")

    headers = _headers(client)
    monkeypatch.setattr(documents, "_insert", broken)
    response = _upload(client, headers)
    assert response.status_code == 500
    assert "database" not in response.text
    assert _stored_files() == []


# --- Other students ---


@pytest.mark.parametrize(
    ("method", "suffix", "body"),
    [
        ("GET", "", None),
        ("GET", "/file", None),
        ("GET", "/chunks", None),
        ("POST", "/retry", None),
        ("PATCH", "", {"display_name": "Stolen"}),
        ("DELETE", "", None),
    ],
)
def test_another_students_document_looks_like_it_does_not_exist(
    client: TestClient, method: str, suffix: str, body: dict[str, str] | None
) -> None:
    asha = _headers(client)
    ravi = _headers(client, "ravi@example.com")
    document = _upload(client, asha).json()

    def error_for(document_id: str) -> tuple[int, str, str]:
        url = f"{URL}/{document_id}{suffix}"
        response = client.request(method, url, headers=ravi, json=body)
        error = response.json()["error"]
        return response.status_code, error["code"], error["message"]

    assert error_for(document["id"]) == error_for(str(uuid.uuid4()))
    assert error_for(document["id"])[0] == 404

    # And nothing changed for the owner.
    assert client.get(f"{URL}/{document['id']}", headers=asha).json() == document
    assert client.get(f"{URL}/{document['id']}/file", headers=asha).content == PDF


def test_list_shows_only_your_own(client: TestClient) -> None:
    asha = _headers(client)
    ravi = _headers(client, "ravi@example.com")
    _upload(client, asha)
    assert client.get(URL, headers=ravi).json() == {"items": [], "total": 0}


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", ""),
        ("POST", "/upload"),
        ("GET", f"/{uuid.uuid4()}"),
        ("GET", f"/{uuid.uuid4()}/file"),
        ("GET", f"/{uuid.uuid4()}/chunks"),
        ("POST", f"/{uuid.uuid4()}/retry"),
        ("PATCH", f"/{uuid.uuid4()}"),
        ("DELETE", f"/{uuid.uuid4()}"),
    ],
)
def test_login_is_always_needed(client: TestClient, method: str, path: str) -> None:
    assert client.request(method, URL + path).status_code == 401


# --- List, rename, delete, download ---


def test_list_pages_and_filter(client: TestClient) -> None:
    headers = _headers(client)
    for number in range(3):
        _upload(client, headers, make_pdf([f"File {number}"]), f"{number}.pdf")

    def names(query: str) -> tuple[list[str], int]:
        page = client.get(f"{URL}?{query}", headers=headers).json()
        return [item["display_name"] for item in page["items"]], page["total"]

    assert names("limit=2") == (["2.pdf", "1.pdf"], 3)
    assert names("limit=2&offset=2") == (["0.pdf"], 3)
    assert names("status=pending")[1] == 3
    assert names("status=completed") == ([], 0)
    for bad in ("limit=0", "limit=101", "offset=-1", "status=unknown"):
        assert client.get(f"{URL}?{bad}", headers=headers).status_code == 422


def test_rename(client: TestClient) -> None:
    headers = _headers(client)
    url = f"{URL}/{_upload(client, headers).json()['id']}"
    response = client.patch(url, headers=headers, json={"display_name": "  DBMS Unit 1 "})
    assert response.json()["display_name"] == "DBMS Unit 1"
    bad_bodies: list[dict[str, Any]] = [
        {"display_name": "  "},
        {"display_name": "x" * 201},
        {"display_name": "safe\u202efdp.exe"},
        {"display_name": None},
        {"display_name": "ok", "status": "completed"},
        {},
    ]
    for body in bad_bodies:
        assert client.patch(url, headers=headers, json=body).status_code == 422
    assert client.get(url, headers=headers).json()["display_name"] == "DBMS Unit 1"


def test_delete_removes_the_file_and_allows_a_new_upload(client: TestClient) -> None:
    headers = _headers(client)
    url = f"{URL}/{_upload(client, headers).json()['id']}"
    assert client.delete(url, headers=headers).status_code == 204
    assert _stored_files() == []
    assert client.get(url, headers=headers).status_code == 404
    assert client.delete(url, headers=headers).status_code == 404
    assert _upload(client, headers).status_code == 202


def test_delete_works_even_if_the_file_cannot_be_removed(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_: str) -> None:
        raise PermissionError("file is locked")

    headers = _headers(client)
    url = f"{URL}/{_upload(client, headers).json()['id']}"
    monkeypatch.setattr(get_storage(), "delete", broken)
    assert client.delete(url, headers=headers).status_code == 204
    assert client.get(url, headers=headers).status_code == 404


def test_download(client: TestClient) -> None:
    headers = _headers(client)
    url = f"{URL}/{_upload(client, headers).json()['id']}/file"
    response = client.get(url, headers=headers)
    assert response.content == PDF
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "private, no-store"

    part = client.get(url, headers=headers | {"Range": "bytes=0-4"})
    assert (part.status_code, part.content) == (206, b"%PDF-")


# --- Database rules ---


@pytest.mark.parametrize(
    ("change", "constraint"),
    [
        ({"status": "done"}, "ck_documents_status_valid"),
        ({"size_bytes": 0}, "ck_documents_size_positive"),
        ({"page_count": 0}, "ck_documents_page_count_positive"),
        ({"user_id": uuid.uuid4()}, "fk_documents_user_id_users"),
    ],
)
def test_database_rejects_bad_documents(
    client: TestClient, session: Session, change: dict[str, Any], constraint: str
) -> None:
    register(client)
    values: dict[str, Any] = {
        "user_id": session.scalars(select(User.id)).one(),
        "display_name": "x",
        "storage_key": "x",
        "sha256": "x",
        "size_bytes": 1,
        "mime_type": "application/pdf",
        "page_count": 1,
    }
    session.add(Document(**(values | change)))
    with pytest.raises(IntegrityError, match=constraint):
        session.commit()
