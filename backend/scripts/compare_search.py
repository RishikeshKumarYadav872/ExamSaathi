"""Compares search by meaning, keyword search, and both together. Free, nothing leaves your PC.

    uv run python scripts/compare_search.py
    uv run python scripts/compare_search.py --extra ../frontend/node_modules/next/dist/docs

Everything except the method is the same: documents, passages, questions and settings.
Our own documents are only a small library, where finding something is easy. "--extra" adds
other texts that no question is about, here the guides that come with Next.js.
"""

import argparse
import json
import random
import statistics
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.providers import embeddings  # noqa: E402
from scripts.evaluate import (  # noqa: E402
    FOLDER,
    Evidence,
    Library,
    Method,
    Strict,
    load_dataset,
    load_documents,
    score_retrieval,
)

METHODS: tuple[Method, ...] = ("vector", "keywords", "hybrid")
DEPTHS = (1, 3, 8, 20)
READ_BY_GEMINI = 8


class SearchQuestion(Strict):
    id: str
    type: Literal["exact", "reworded", "plain", "earlier"]
    question: str
    evidence: list[Evidence]


class SearchDataset(Strict):
    version: str
    note: str
    questions: list[SearchQuestion]


def load_search_questions() -> list[SearchQuestion]:
    """The questions written for this comparison, and the earlier ones that have an answer."""
    text = (FOLDER / "search_questions.json").read_text("utf-8")
    return SearchDataset.model_validate_json(text).questions + [
        SearchQuestion(
            id=q.id, type="earlier", question=q.standalone or q.question, evidence=q.evidence
        )
        for q in load_dataset().questions
        if q.evidence
    ]


def measure(library: Library, question: SearchQuestion, method: Method) -> dict[str, float]:
    passages = library.search(question.question, max(DEPTHS), method)
    result = {
        f"recall@{depth}": score_retrieval(question.evidence, passages[:depth])["recall"]
        for depth in DEPTHS
    }
    read = score_retrieval(question.evidence, passages[:READ_BY_GEMINI])
    result[f"precision@{READ_BY_GEMINI}"] = read["precision"]
    result["reciprocal_rank"] = read["reciprocal_rank"]
    return result


def compare(first: Sequence[float], second: Sequence[float]) -> dict[str, float | list[float]]:
    """Question by question: is the second method better, and could that be luck?

    The interval comes from drawing the questions again many times (bootstrap). If it contains
    0, the difference may be only luck.
    """
    differences = [b - a for a, b in zip(first, second, strict=True)]
    rng = random.Random(1)  # noqa: S311 - for statistics, not for security
    means = sorted(statistics.mean(rng.choices(differences, k=len(first))) for _ in range(5000))
    return {
        "better": sum(d > 0 for d in differences),
        "worse": sum(d < 0 for d in differences),
        "difference": round(statistics.mean(differences), 3),
        "interval_95": [round(means[124], 3), round(means[4875], 3)],
    }


def load_extra(folder: Path, files: int) -> dict[str, list[str]]:
    """Files spread evenly over the folder, each as one page."""
    paths = sorted(folder.rglob("*.md*"))
    step = max(1, len(paths) // files)
    return {
        path.relative_to(folder).as_posix(): [path.read_text("utf-8")]
        for path in paths[::step][:files]
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extra", type=Path, help="folder with Markdown files to add")
    parser.add_argument("--extra-files", type=int, default=150)
    options = parser.parse_args()
    questions = load_search_questions()
    documents = load_documents()
    if options.extra:
        documents |= load_extra(options.extra, options.extra_files)
    library = Library(documents)
    scores = {m: {q.id: measure(library, q, m) for q in questions} for m in METHODS}
    groups = {"all": questions} | {
        name: [q for q in questions if q.type == name]
        for name in ("exact", "reworded", "plain", "earlier")
    }

    summary: dict[str, dict[Method, dict[str, float]]] = {}
    print(f"{len(questions)} questions, {len(library)} chunks")
    for name, group in groups.items():
        summary[name] = {}
        print(f"\n{name} ({len(group)} questions)")
        for method in METHODS:
            rows = [scores[method][q.id] for q in group]
            means = {key: round(statistics.mean(row[key] for row in rows), 3) for key in rows[0]}
            summary[name][method] = means
            print(f"  {method:9}" + "".join(f"  {k} {v:.3f}" for k, v in means.items()))

    comparisons = {
        f"hybrid against {method}, {metric}": compare(
            [scores[method][q.id][metric] for q in questions],
            [scores["hybrid"][q.id][metric] for q in questions],
        )
        for method in ("vector", "keywords")
        for metric in ("reciprocal_rank", "recall@8")
    }
    print("\n" + json.dumps(comparisons, indent=2))

    settings = get_settings()
    result = {
        "time": datetime.now(UTC).isoformat(timespec="seconds"),
        "settings": {
            "embedding_model": embeddings.MODEL_NAME,
            "chunk_tokens": settings.chunk_tokens,
            "chunk_overlap_tokens": settings.chunk_overlap_tokens,
            "search_candidates": settings.search_candidates,
            "rrf_constant": settings.rrf_constant,
        },
        "extra_files": options.extra_files if options.extra else 0,
        "chunks": len(library),
        "summary": summary,
        "comparisons": comparisons,
        "questions": [
            {"id": q.id, "question": q.question} | {m: scores[m][q.id] for m in METHODS}
            for q in questions
        ],
    }
    target = FOLDER / "results" / f"{datetime.now(UTC):%Y%m%d-%H%M%S}-search.json"
    target.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", "utf-8")
    print(f"\nSaved in {target}")


if __name__ == "__main__":
    main()
