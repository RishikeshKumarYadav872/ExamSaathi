import uuid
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
