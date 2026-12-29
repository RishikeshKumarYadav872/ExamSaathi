import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.providers.storage import LocalFileStorage, new_storage_key


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "source.pdf"
    path.write_bytes(b"content")
    return path


def test_save_read_delete(tmp_path: Path, source: Path) -> None:
    storage = LocalFileStorage(tmp_path / "files")
    key = new_storage_key(uuid.uuid4())
    storage.save(key, source)
    assert storage.get_path(key).read_bytes() == b"content"
    storage.delete(key)
    with pytest.raises(FileNotFoundError):
        storage.get_path(key)
    storage.delete(key)  # Deleting twice is fine.


@pytest.mark.parametrize("key", ["../secret.pdf", "/etc/passwd", "a/b.pdf", "", "C:\\x.pdf"])
def test_other_paths_are_refused(tmp_path: Path, source: Path, key: str) -> None:
    storage = LocalFileStorage(tmp_path / "files")
    with pytest.raises(ValueError, match="Invalid storage key"):
        storage.save(key, source)
    with pytest.raises(ValueError, match="Invalid storage key"):
        storage.get_path(key)
    with pytest.raises(ValueError, match="Invalid storage key"):
        storage.delete(key)


def test_only_our_own_old_files_are_listed_for_cleaning(tmp_path: Path, source: Path) -> None:
    root = tmp_path / "files"
    storage = LocalFileStorage(root)
    old, new = (new_storage_key(uuid.uuid4()) for _ in range(2))
    storage.save(old, source)
    storage.save(new, source)
    unfinished = old.replace(".pdf", ".part")
    (root / unfinished).write_bytes(b"half")
    (root / "somebody").mkdir()
    (root / "somebody" / "holiday.pdf").write_bytes(b"not ours")
    (root / "readme.txt").write_bytes(b"not ours")
    now = datetime.now(UTC)
    for path in root.rglob("*"):
        if path.is_file() and path != storage.get_path(new):
            os.utime(path, ((now - timedelta(days=2)).timestamp(),) * 2)
    assert set(storage.list_older_than(now - timedelta(days=1))) == {old, unfinished}
    storage.delete(unfinished)
    assert storage.list_older_than(now - timedelta(days=1)) == [old]


def test_failed_save_leaves_nothing(
    tmp_path: Path, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def disk_full(_: int) -> None:
        raise OSError("No space left on device")

    monkeypatch.setattr("app.providers.storage.os.fsync", disk_full)
    storage = LocalFileStorage(tmp_path / "files")
    with pytest.raises(OSError, match="No space"):
        storage.save(new_storage_key(uuid.uuid4()), source)
    assert [path for path in (tmp_path / "files").rglob("*") if path.is_file()] == []
