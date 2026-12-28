"""Decides whether an uploaded file is a PDF that we can use.

PDF engines are large C++ programs that read files from strangers. A harmful PDF can make
one crash, hang or use all memory. So we open every new PDF in a separate process: if it
dies, only that one upload fails.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from threading import BoundedSemaphore

import structlog

from app.core.errors import AppError

logger = structlog.get_logger()

INSPECTOR = Path(__file__).with_name("inspect_pdf.py")
TIMEOUT_SECONDS = 20
# At most this many inspections at once, so many uploads cannot use up the server.
_slots = BoundedSemaphore(2)


def looks_like_pdf(first_bytes: bytes) -> bool:
    """The PDF standard's readers accept the marker anywhere in the first 1024 bytes."""
    return b"%PDF-" in first_bytes[:1024]


def count_pages(path: Path) -> int:
    """Open the PDF and return its number of pages, or raise an error for the user."""
    # Only what Python needs to start. The new process must not see our secrets.
    environment = {
        name: os.environ[name] for name in ("PATH", "SYSTEMROOT", "LANG") if name in os.environ
    }
    try:
        with _slots:
            process = subprocess.run(  # noqa: S603 - fixed program, and the path is ours
                [sys.executable, "-I", str(INSPECTOR), str(path)],
                capture_output=True,
                timeout=TIMEOUT_SECONDS,
                env=environment,
                check=True,
            )
        result = json.loads(process.stdout)
    except (subprocess.SubprocessError, json.JSONDecodeError) as exc:
        logger.warning("pdf_inspection_failed", error_type=type(exc).__name__)
        result = {"error": "unreadable"}

    if result.get("error") == "password":
        raise AppError(
            "PDF_PASSWORD_PROTECTED",
            "This PDF is protected with a password. Remove the password and try again.",
            422,
        )
    if "page_count" not in result:
        raise AppError("PDF_UNREADABLE", "This PDF is damaged and cannot be opened.", 422)
    return int(result["page_count"])
