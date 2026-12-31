"""Uses the real model. Download it once with: uv run python scripts/download_model.py"""

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from threading import BoundedSemaphore

import numpy as np
import pytest

from app.core.config import get_settings
from app.ingestion.chunk import TOKENIZER_FILE
from app.providers import reranker
from app.repositories.chunks import SearchHit
from app.services.search import rerank

QUESTION = "Which language frees unused objects by itself?"
JAVA = "A garbage collector removes objects that nobody uses any more."
CODES = range(10, 34)


def test_scores_have_the_order_of_the_passages() -> None:
    fits, other = reranker.score(QUESTION, [JAVA, "Bananas grow in warm countries."])
    assert fits > other
    assert reranker.score(QUESTION, ["Bananas grow in warm countries.", JAVA]) == pytest.approx(
        [other, fits], abs=1e-3
    )
    assert reranker.score(QUESTION, []) == []


def test_question_and_passage_are_read_together() -> None:
    """The same passage must get another score for another question."""
    assert reranker.score(QUESTION, [JAVA])[0] > reranker.score("What is malloc?", [JAVA])[0]


def test_strange_texts_are_no_problem() -> None:
    texts = ["", "🙂", "word " * 5000, "नमस्ते", "\x00"]
    assert len(reranker.score("x " * 500, texts)) == 5


def test_the_token_counts_of_our_chunks_are_right_for_this_model() -> None:
    """Otherwise it could silently ignore the end of a normal chunk."""
    own = get_settings().models_dir / reranker.MODEL_NAME / "tokenizer.json"
    assert own.read_bytes() == TOKENIZER_FILE.read_bytes()
    assert reranker._model().max_seq_length == 512


def test_first_requests_at_the_same_moment_load_one_model(monkeypatch: pytest.MonkeyPatch) -> None:
    loaded = 0

    class SlowModel:
        def __init__(self, *_: object, **__: object) -> None:
            nonlocal loaded
            loaded += 1
            time.sleep(0.2)

        def predict(self, pairs: list[tuple[str, str]], **_: object) -> object:
            return np.zeros(len(pairs))

    monkeypatch.setattr("sentence_transformers.CrossEncoder", SlowModel)
    monkeypatch.setattr(reranker, "_model", lru_cache(reranker._model.__wrapped__))
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: reranker.score("question", ["text"]), range(8)))
    assert loaded == 1


def test_missing_model_gives_a_helpful_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(get_settings(), "models_dir", tmp_path)
    with pytest.raises(RuntimeError, match="download_model"):
        reranker._model.__wrapped__()


# --- The search step that uses it ---


def _hits(*texts: str) -> list[SearchHit]:
    return [SearchHit(uuid.uuid4(), "a.pdf", 1, text, 0.5, 0) for text in texts]


def _use_scores(monkeypatch: pytest.MonkeyPatch, scores: dict[str, float]) -> None:
    monkeypatch.setattr(reranker, "score", lambda _, texts: [scores[text] for text in texts])


def test_model_and_search_decide_together(monkeypatch: pytest.MonkeyPatch) -> None:
    # The model says b, c, a. First and second place (b) beats third and first (a).
    _use_scores(monkeypatch, {"a": -9, "b": 5, "c": 1})  # "d" would be an error.
    result = rerank("?", _hits("a", "b", "c", "d"), 3)
    assert [hit.content for hit in result] == ["b", "a", "c", "d"]


def test_the_model_decides_ties(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_scores(monkeypatch, {"a": 1, "b": 2})
    assert [hit.content for hit in rerank("?", _hits("a", "b"), 10)] == ["b", "a"]


def test_the_right_code_stays_among_the_best_8() -> None:
    """The model alone prefers other pages here, because it reads "E61" and "E-61" differently."""
    pages = {n: f"Error E-{n}: the fan is not connected. Start the device again." for n in CODES}
    for code, page in pages.items():
        others = [text for text in pages.values() if text != page][:19]
        result = rerank(f"E{code}", _hits(page, *others), 10)
        assert page in [hit.content for hit in result[:3]], code


def test_equal_scores_keep_the_order_of_the_search(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_scores(monkeypatch, {"a": 1, "b": 1, "c": 1})
    assert [hit.content for hit in rerank("?", _hits("c", "a", "b"), 20)] == ["c", "a", "b"]


def test_with_too_many_waiting_the_search_continues_without_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    slots = BoundedSemaphore(1)
    monkeypatch.setattr(reranker, "_slots", slots)
    monkeypatch.setattr(reranker, "MAX_WAIT_SECONDS", 0.05)
    hits = _hits("a", "b")
    with slots:
        assert rerank("?", hits, 20) == hits
    assert "rerank_skipped" in capsys.readouterr().out
    # Afterwards it works again, also after a failure.
    rerank("?", hits, 20)
    monkeypatch.setattr(reranker, "_model", lambda: None)
    rerank("?", hits, 20)
    assert "rerank_failed" in capsys.readouterr().out
    assert slots.acquire(blocking=False)


def test_a_broken_reranker_does_not_stop_the_search(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken(question: str, texts: list[str]) -> list[float]:
        raise RuntimeError(f"cannot read {texts}")

    monkeypatch.setattr(reranker, "score", broken)
    hits = _hits("my private notes", "b")
    assert rerank("?", hits, 20) == hits
    logs = capsys.readouterr().out
    assert "rerank_failed" in logs
    assert "private" not in logs


def test_nothing_found_or_switched_off(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert rerank("?", [], 20) == []
    monkeypatch.setattr(reranker, "_model", None)  # It is not even loaded.
    hits = _hits("a", "b")
    assert rerank("?", hits, 0) == hits
    assert "rerank_failed" not in capsys.readouterr().out
