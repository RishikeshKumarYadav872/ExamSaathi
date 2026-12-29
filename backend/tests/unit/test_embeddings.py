"""Uses the real model. Download it once with: uv run python scripts/download_model.py"""

import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import pytest

from app.core.config import get_settings
from app.ingestion.chunk import TOKENIZER_FILE
from app.providers import embeddings
from scripts import download_model


def test_one_normalized_vector_per_text_in_the_same_order() -> None:
    texts = ["A long text about normalization. " * 40, "Short.", "Paging and segmentation."]
    vectors = embeddings.embed_passages(texts)
    assert vectors.shape == (3, embeddings.DIMENSIONS)
    assert vectors.dtype == np.float32
    np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-5)
    for text, vector in zip(texts, vectors, strict=True):
        np.testing.assert_allclose(embeddings.embed_passages([text])[0], vector, atol=1e-4)


def test_similar_meaning_without_shared_words_is_closer() -> None:
    passages = embeddings.embed_passages(
        ["How to fix a vehicle engine", "Rules for organising database tables", "Photosynthesis"]
    )
    assert int(np.argmax(passages @ embeddings.embed_query("car repair"))) == 0


def test_only_questions_get_the_instruction() -> None:
    question = "What is a deadlock?"
    with_instruction, without = embeddings.embed_passages(
        [embeddings.QUERY_INSTRUCTION + question, question]
    )
    result = embeddings.embed_query(question)
    np.testing.assert_allclose(result, with_instruction, atol=1e-4)
    assert not np.allclose(result, without, atol=1e-2)


def test_many_threads_can_search_at_once() -> None:
    questions = [f"What is topic {n}?" + " Explain it." * n for n in range(24)]
    expected = [embeddings.embed_query(question) for question in questions]
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(embeddings.embed_query, questions))
    np.testing.assert_allclose(results, expected, atol=1e-4)


def test_first_requests_at_the_same_moment_load_one_model(monkeypatch: pytest.MonkeyPatch) -> None:
    loaded = 0

    class SlowModel:
        def __init__(self, *_: object, **__: object) -> None:
            nonlocal loaded
            loaded += 1
            time.sleep(0.2)

        def encode(self, texts: list[str], **_: object) -> embeddings.Vectors:
            return np.zeros((len(texts), embeddings.DIMENSIONS), dtype=np.float32)

    monkeypatch.setattr("sentence_transformers.SentenceTransformer", SlowModel)
    monkeypatch.setattr(embeddings, "_model", lru_cache(embeddings._model.__wrapped__))
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(embeddings.embed_query, ["question"] * 8))
    assert loaded == 1


def test_chunks_are_counted_with_the_tokenizer_of_this_model() -> None:
    """Otherwise the model could silently cut off the end of a chunk."""
    own = get_settings().models_dir / embeddings.MODEL_NAME / "tokenizer.json"
    assert own.read_bytes() == TOKENIZER_FILE.read_bytes()
    assert embeddings._model().max_seq_length == 512


def test_missing_model_gives_a_helpful_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(get_settings(), "models_dir", tmp_path)
    with pytest.raises(RuntimeError, match="download_model"):
        embeddings._model.__wrapped__()


def test_a_changed_model_file_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        download_model, "_download", lambda _, target: target.write_bytes(b"harmful")
    )
    with pytest.raises(SystemExit, match="not the file we expect"):
        download_model.main(tmp_path)
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == []


def test_only_missing_or_damaged_files_are_downloaded(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    good, damaged = b"good", b"damaged"
    fingerprint = hashlib.sha256(good).hexdigest()
    files = {"a.json": fingerprint, "b.json": fingerprint}
    model = download_model.Model("someone/some-model", "abc123", files)
    monkeypatch.setattr(download_model, "MODELS", {"some-model": model})
    folder = tmp_path / "some-model"
    folder.mkdir()
    (folder / "a.json").write_bytes(good)
    (folder / "b.json").write_bytes(damaged)
    asked = []

    def fake_download(url: str, target: Path) -> None:
        asked.append(url)
        target.write_bytes(good)

    monkeypatch.setattr(download_model, "_download", fake_download)
    download_model.main(tmp_path)
    assert asked == ["https://huggingface.co/someone/some-model/resolve/abc123/b.json"]
    assert (folder / "b.json").read_bytes() == good
