"""How long does reranking take, and how much memory? python scripts/benchmark_reranker.py

Passages have the usual size of our chunks (350 tokens). Nothing leaves your PC.
"""

import statistics
import sys
import time
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.core.config import get_settings
from app.evaluation.dataset import load_documents
from app.ingestion.chunk import split_pages
from app.providers import embeddings, reranker

QUESTION = "What happens if the power fails in the middle of a transaction?"


def memory_mb() -> float | None:
    status = Path("/proc/self/status")  # Linux only.
    if not status.exists():
        return None
    line = next(line for line in status.read_text().splitlines() if line.startswith("VmRSS"))
    return int(line.split()[1]) / 1024


def main() -> None:
    # Our documents have short pages, so we join them until every chunk is full.
    text = "\n".join(page for pages in load_documents().values() for page in pages)
    full = [chunk for chunk in split_pages([text]) if chunk.token_count > 300]
    passages = [full[i % len(full)].content for i in range(40)]
    print(f"{torch.get_num_threads()} threads, chunks of {get_settings().chunk_tokens} tokens")

    embeddings.load()
    before = memory_mb()
    started = time.perf_counter()
    reranker.load()
    print(f"loading the reranker: {time.perf_counter() - started:.1f} s", end="")
    print("" if before is None else f", memory +{(memory_mb() or 0) - before:.0f} MB")
    for count in (0, 8, 10, 20, 30, 40):
        times = []
        for _ in range(8):
            started = time.perf_counter()
            embeddings.embed_query(QUESTION)
            reranker.score(QUESTION, passages[:count])
            times.append((time.perf_counter() - started) * 1000)
        name = "only the question's vector" if count == 0 else f"and reranking {count} passages"
        print(f"{name:28} median {statistics.median(times):6.0f} ms, slowest {max(times):6.0f} ms")
    if before is not None:
        print(f"memory at the end: +{(memory_mb() or 0) - before:.0f} MB")


if __name__ == "__main__":
    main()
