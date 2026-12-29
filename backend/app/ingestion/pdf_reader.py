"""Opens PDFs safely: checks new uploads, and extracts their text.

PDF engines are large C++ programs that read files from strangers. A harmful PDF can make
one crash, hang or use all memory. So we open every PDF in a separate process: if it dies,
only that one document fails.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from threading import BoundedSemaphore
from typing import Any

import structlog

from app.core.errors import AppError
from app.ingestion.failures import UnusableDocument
from app.ingestion.types import Bookmark

logger = structlog.get_logger()

PDF_PROCESS = Path(__file__).with_name("pdf_process.py")
COUNT_TIMEOUT_SECONDS = 20
OUTLINE_TIMEOUT_SECONDS = 20
EXTRACT_TIMEOUT_SECONDS = 300
# At most this many upload checks at once, so many uploads cannot use up the server.
_upload_slots = BoundedSemaphore(2)

_ERROR_CODES = {"password": "PDF_PASSWORD_PROTECTED", "too_much_text": "TOO_MUCH_TEXT"}


def looks_like_pdf(first_bytes: bytes) -> bool:
    """The PDF standard's readers accept the marker anywhere in the first 1024 bytes."""
    return b"%PDF-" in first_bytes[:1024]


def count_pages(path: Path) -> int:
    """For uploads: open the PDF and return its number of pages, or an error for the user."""
    with _upload_slots:
        result = _run("count", path, COUNT_TIMEOUT_SECONDS)
    if result.get("error") == "password":
        raise AppError(
            "PDF_PASSWORD_PROTECTED",
            "This PDF is protected with a password. Remove the password and try again.",
            422,
        )
    if "page_count" not in result:
        raise AppError("PDF_UNREADABLE", "This PDF is damaged and cannot be opened.", 422)
    return int(result["page_count"])


def extract_pages(path: Path) -> list[str]:
    """For the worker: the raw text of every page, in order. The first item is page 1."""
    result = _run("extract", path, EXTRACT_TIMEOUT_SECONDS)
    if "pages" not in result:
        raise UnusableDocument(_ERROR_CODES.get(str(result.get("error")), "PDF_UNREADABLE"))
    return [str(page) for page in result["pages"]]


def read_outline(path: Path) -> list[Bookmark]:
    """For the worker: the bookmarks of the PDF. A damaged list is the same as no list."""
    result = _run("outline", path, OUTLINE_TIMEOUT_SECONDS)
    return [
        Bookmark(int(level), str(title), int(page))
        for level, title, page in result.get("bookmarks", [])
    ]


def _run(command: str, path: Path, timeout: int) -> dict[str, Any]:
    # Only what Python needs to start. The new process must not see our secrets.
    environment = {
        name: os.environ[name] for name in ("PATH", "SYSTEMROOT", "LANG") if name in os.environ
    }
    try:
        process = subprocess.run(  # noqa: S603 - fixed program, and the path is ours
            [sys.executable, "-I", str(PDF_PROCESS), command, str(path)],
            capture_output=True,
            timeout=timeout,
            env=environment,
            check=True,
        )
        result: dict[str, Any] = json.loads(process.stdout)
    except (subprocess.SubprocessError, json.JSONDecodeError) as exc:
        logger.warning("pdf_process_failed", command=command, error_type=type(exc).__name__)
        return {"error": "unreadable"}
    return result
