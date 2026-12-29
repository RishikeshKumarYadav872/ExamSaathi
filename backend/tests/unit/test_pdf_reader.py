"""Runs the real inspection process on good, bad and harmful files."""

import subprocess
import sys
from pathlib import Path

import pytest

from app.core.errors import AppError
from app.ingestion import pdf_process, pdf_reader
from app.ingestion.failures import UnusableDocument
from tests.pdf_files import make_pdf


def _write(tmp_path: Path, content: bytes) -> Path:
    path = tmp_path / "upload.pdf"
    path.write_bytes(content)
    return path


def test_pages_are_counted(tmp_path: Path) -> None:
    assert pdf_reader.count_pages(_write(tmp_path, make_pdf(["One", "Two", "Three"]))) == 3


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (make_pdf(["Secret"], encrypted=True), "PDF_PASSWORD_PROTECTED"),
        (make_pdf(["Cut off"])[:200], "PDF_UNREADABLE"),
        (b"%PDF-1.4\nnothing else", "PDF_UNREADABLE"),
        (make_pdf([]), "PDF_UNREADABLE"),
    ],
    ids=["password", "cut", "only-header", "no-pages"],
)
def test_unusable_pdfs_are_refused(tmp_path: Path, content: bytes, code: str) -> None:
    with pytest.raises(AppError) as error:
        pdf_reader.count_pages(_write(tmp_path, content))
    assert error.value.code == code
    assert error.value.status_code == 422


@pytest.mark.parametrize(
    "program",
    [
        "import os; os._exit(139)",
        # A correct answer, but too late. Only the time limit can refuse it.
        """import time; time.sleep(15); print('{"page_count": 1}')""",
        "print('not json')",
    ],
    ids=["crash", "hang", "garbage"],
)
def test_a_crash_or_hang_only_fails_this_upload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, program: str
) -> None:
    fake = tmp_path / "fake.py"
    fake.write_text(program)
    monkeypatch.setattr(pdf_reader, "PDF_PROCESS", fake)
    monkeypatch.setattr(pdf_reader, "COUNT_TIMEOUT_SECONDS", 2)
    with pytest.raises(AppError) as error:
        pdf_reader.count_pages(_write(tmp_path, make_pdf(["One"])))
    assert error.value.code == "PDF_UNREADABLE"


def test_the_inspection_process_cannot_see_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spy = tmp_path / "spy.py"
    spy.write_text(
        "import json, os\n"
        "found = [n for n in ('JWT_SECRET', 'DATABASE_URL', 'REDIS_URL') if n in os.environ]\n"
        "print(json.dumps({'page_count': 1 + len(found)}))\n"
    )
    monkeypatch.setattr(pdf_reader, "PDF_PROCESS", spy)
    assert pdf_reader.count_pages(_write(tmp_path, b"")) == 1


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such limits")
@pytest.mark.parametrize(("megabytes", "allowed"), [(100, True), (2048, False)])
def test_memory_is_limited(megabytes: int, allowed: bool) -> None:
    program = (
        "from app.ingestion.pdf_process import limit_resources\n"
        f"limit_resources(20); bytearray({megabytes} * 1024 * 1024)"
    )
    process = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True)  # noqa: S603
    assert (process.returncode == 0) is allowed
    assert ("MemoryError" in process.stderr) is not allowed


def test_text_is_extracted_page_by_page(tmp_path: Path) -> None:
    pages = pdf_reader.extract_pages(_write(tmp_path, make_pdf(["One", "", "Three\nlines"])))
    assert pages == ["One", "", "Three\r\nlines"]


def test_line_end_hyphens_are_marked(tmp_path: Path) -> None:
    """The cleaning step depends on this behaviour of the PDF engine."""
    pages = pdf_reader.extract_pages(_write(tmp_path, make_pdf(["exam-\nple"])))
    assert pages == ["exam\x02ple"]


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (make_pdf(["Secret"], encrypted=True), "PDF_PASSWORD_PROTECTED"),
        (b"%PDF-1.4\nnothing else", "PDF_UNREADABLE"),
    ],
)
def test_unusable_files_have_a_reason(tmp_path: Path, content: bytes, code: str) -> None:
    with pytest.raises(UnusableDocument) as error:
        pdf_reader.extract_pages(_write(tmp_path, content))
    assert error.value.code == code


def test_endless_text_is_stopped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pdf_process, "MAX_CHARACTERS", 100)
    path = _write(tmp_path, make_pdf(["x" * 60, "y" * 60]))
    assert pdf_process.read("extract", str(path)) == {"error": "too_much_text"}


def test_bookmarks_are_read_with_level_and_page(tmp_path: Path) -> None:
    bookmarks = [(0, "Book", 1), (1, "Unit 1", 1), (1, "Unit 2", 3), (0, "No page", 0)]
    path = _write(tmp_path, make_pdf(["One", "Two", "Three"], bookmarks=bookmarks))
    assert pdf_reader.read_outline(path) == [(0, "Book", 1), (1, "Unit 1", 1), (1, "Unit 2", 3)]
    assert pdf_reader.read_outline(_write(tmp_path, make_pdf(["One"]))) == []


def test_endless_bookmarks_are_stopped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pdf_process, "MAX_BOOKMARKS", 5)
    bookmarks = [(0, f"Page {n}", 1) for n in range(20)]
    path = _write(tmp_path, make_pdf(["One"], bookmarks=bookmarks))
    bookmarks_read = pdf_process.read("outline", str(path))["bookmarks"]
    assert isinstance(bookmarks_read, list) and len(bookmarks_read) == 5
