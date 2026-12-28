"""Where uploaded files are kept.

Development uses a folder. Hosting (Phase 16) can add an S3 version with the same three
methods, and no other code has to change.
"""

import os
import re
import shutil
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from app.core.config import get_settings


class FileStorage(Protocol):
    def save(self, key: str, source: Path) -> None:
        """Store a copy of the file. It is either complete or not there at all."""

    def get_path(self, key: str) -> Path:
        """A local path for reading. An S3 version would download the file first."""

    def delete(self, key: str) -> None:
        """Delete the file. Deleting a file that is already gone is fine."""


class LocalFileStorage:
    # Exactly the keys that new_storage_key() makes, so "../../etc/passwd" cannot pass.
    _KEY = re.compile(r"[0-9a-f-]{36}/[0-9a-f-]{36}\.pdf")

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def _path(self, key: str) -> Path:
        if not self._KEY.fullmatch(key):
            raise ValueError("Invalid storage key")
        return self._root / key

    def save(self, key: str, source: Path) -> None:
        target = self._path(key)
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        partial = target.with_suffix(".part")
        try:
            with source.open("rb") as reader, partial.open("xb") as writer:
                shutil.copyfileobj(reader, writer)
                writer.flush()
                os.fsync(writer.fileno())  # Really on the disk, not only in memory.
            # Renaming happens in one step, so nobody can ever see half a file.
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)

    def get_path(self, key: str) -> Path:
        path = self._path(key)
        if not path.is_file():
            raise FileNotFoundError(key)
        return path

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


def new_storage_key(user_id: uuid.UUID) -> str:
    return f"{user_id}/{uuid.uuid4()}.pdf"


@lru_cache
def get_storage() -> FileStorage:
    return LocalFileStorage(get_settings().storage_dir)
