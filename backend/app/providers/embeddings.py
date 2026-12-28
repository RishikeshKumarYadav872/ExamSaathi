"""Turns text into vectors: 384 numbers that describe its meaning.

The model runs on our own processor, so no text leaves the server. Everything that is
specific to the model is in this file.
"""

from collections.abc import Sequence
from functools import lru_cache
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from app.providers.model_files import get_folder, load_lock

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

# Stored with every vector. Vectors of different models must never be compared.
MODEL_NAME = "bge-small-en-v1.5"
DIMENSIONS = 384
# The model was trained with this sentence in front of questions, but not of documents.
QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "
# Measured: on a processor, small batches are faster than the usual 32.
BATCH_SIZE = 8

Vectors = NDArray[np.float32]


def embed_passages(texts: Sequence[str]) -> Vectors:
    """One row per text, in the same order."""
    return _embed(texts)


def embed_query(question: str) -> Vectors:
    vector: Vectors = _embed([QUERY_INSTRUCTION + question])[0]
    return vector


def load() -> None:
    """Load the model now instead of at first use. It takes several seconds."""
    embed_query("warm up")


def _embed(texts: Sequence[str]) -> Vectors:
    with load_lock:
        model = _model()
    # The model also normalizes: every vector has length 1, so only its direction (the
    # meaning) counts.
    vectors = model.encode(
        list(texts), batch_size=BATCH_SIZE, convert_to_numpy=True, show_progress_bar=False
    )
    return np.asarray(vectors, dtype=np.float32)


@lru_cache
def _model() -> "SentenceTransformer":
    folder = get_folder(MODEL_NAME)
    # Imported here because it takes seconds, and most of the app does not need it.
    from sentence_transformers import SentenceTransformer

    # local_files_only: never go to the internet for a missing file.
    return SentenceTransformer(str(folder), device="cpu", local_files_only=True)
