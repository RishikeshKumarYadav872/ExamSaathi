"""Turns text into vectors: 384 numbers that describe its meaning.

The model runs on our own processor, so no text leaves the server. Everything that is
specific to the model is in this file.
"""

import threading
from collections.abc import Sequence
from functools import lru_cache
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from app.core.config import get_settings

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

# The tokenizer inside the model fails if two threads use it at once, and the API has many.
_lock = threading.Lock()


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
    with _lock:
        # Normalized: every vector has length 1, so only its direction (the meaning) counts.
        vectors = _model().encode(
            list(texts),
            batch_size=BATCH_SIZE,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
    return np.asarray(vectors, dtype=np.float32)


@lru_cache
def _model() -> "SentenceTransformer":
    # Imported here because it takes seconds, and most of the app does not need it.
    from sentence_transformers import SentenceTransformer
    from transformers.utils import logging

    logging.disable_progress_bar()  # type: ignore[no-untyped-call]  # It would end up between our JSON log lines.
    folder = get_settings().embedding_model_dir
    if not (folder / "model.safetensors").is_file():
        raise RuntimeError(f"No model in {folder}. Run: python scripts/download_model.py")
    # local_files_only: never go to the internet for a missing file.
    return SentenceTransformer(str(folder), device="cpu", local_files_only=True)
