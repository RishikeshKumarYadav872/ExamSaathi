"""Judges how well a passage fits a question.

This model reads both together (a "cross-encoder"), so it is more exact than comparing two
vectors. But nothing can be calculated in advance, so it only sees the best search results.
It runs on our own processor, so no text leaves the server.
"""

from collections.abc import Sequence
from functools import lru_cache
from threading import BoundedSemaphore
from typing import TYPE_CHECKING

from app.providers.model_files import get_folder, load_lock

if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder

MODEL_NAME = "ms-marco-MiniLM-L6-v2"
BATCH_SIZE = 8
# Every reading uses all processor cores, so more at once would not finish earlier. They would
# only slow each other down.
_slots = BoundedSemaphore(2)
MAX_WAIT_SECONDS = 2.0


class RerankerBusy(Exception):
    """Too many others are waiting. The caller can go on without the better order."""


def score(question: str, passages: Sequence[str]) -> list[float]:
    """One number per passage, in the same order. Higher fits better.

    The numbers are only for comparing passages. They are not a probability.
    """
    if not passages:
        return []
    with load_lock:
        model = _model()
    pairs = [(question, passage) for passage in passages]
    # Question and passage together may have 512 tokens. If they are longer, the end of the
    # longer one is not read.
    if not _slots.acquire(timeout=MAX_WAIT_SECONDS):
        raise RerankerBusy
    try:
        scores = model.predict(
            pairs, batch_size=BATCH_SIZE, convert_to_numpy=True, show_progress_bar=False
        )
    finally:
        _slots.release()
    return [float(value) for value in scores]


def load() -> None:
    """Load the model now instead of at first use."""
    score("warm up", ["warm up"])


@lru_cache
def _model() -> "CrossEncoder":
    folder = get_folder(MODEL_NAME)
    # Imported here because it takes seconds, and most of the app does not need it.
    from sentence_transformers import CrossEncoder

    # local_files_only: never go to the internet for a missing file.
    model: CrossEncoder = CrossEncoder(str(folder), device="cpu", local_files_only=True)
    return model
