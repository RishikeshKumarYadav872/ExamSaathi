"""Compares search by meaning, keyword search, both together, and reranking.

It is free, and nothing leaves your PC.

    uv run python scripts/compare_search.py
    uv run python scripts/compare_search.py --extra ../frontend/node_modules/next/dist/docs

Everything except the method is the same: documents, passages, questions and settings.
Our own documents are only a small library, where finding something is easy. "--extra" adds
other texts that no question is about, here the guides that come with Next.js.
"""

import argparse
import json
import statistics
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.evaluation.dataset import (  # noqa: E402
    FOLDER,
    Evidence,
    Question,
    Strict,
    load_dataset,
    load_documents,
)
from app.evaluation.library import Library, Method  # noqa: E402
from app.evaluation.measures import compare, score_retrieval  # noqa: E402
from app.providers import embeddings, reranker  # noqa: E402

METHODS: tuple[Method, ...] = ("vector", "keywords", "hybrid", "vector+", "hybrid+")
DEPTHS = (1, 3, 5, 8, 20)
PAIRS: tuple[tuple[Method, Method], ...] = (
    ("vector", "hybrid"),
    ("hybrid", "hybrid+"),
    ("vector", "hybrid+"),
    ("vector+", "hybrid+"),
)
READ_BY_GEMINI = 8


class SearchQuestion(Strict):
    id: str
    type: Literal["exact", "reworded", "plain", "earlier"]
    question: str
    evidence: list[Evidence]


class SearchDataset(Strict):
    version: str
    note: str
    unanswerable: list[str]
    questions: list[SearchQuestion]


def _load() -> SearchDataset:
    return SearchDataset.model_validate_json((FOLDER / "search_questions.json").read_text("utf-8"))


def _earlier() -> list[Question]:
    # Not the test questions: this script helps to choose settings.
    return [q for q in load_dataset().questions if q.split == "development"]


def load_unanswerable_questions() -> list[str]:
    return _load().unanswerable + [q.full_question for q in _earlier() if not q.evidence]


def load_search_questions() -> list[SearchQuestion]:
    """The questions written for this comparison, and the earlier ones that have an answer."""
    return _load().questions + [
        SearchQuestion(id=q.id, type="earlier", question=q.full_question, evidence=q.evidence)
        for q in _earlier()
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


def best_scores(library: Library, questions: Sequence[str]) -> dict[str, float]:
    """The reranker's highest score for each question, lowest question first."""
    scores = {}
    for question in questions:
        passages = library.search(question, max(DEPTHS), "hybrid")
        scores[question] = max(reranker.score(question, [p.content for p in passages]))
    return dict(sorted(scores.items(), key=lambda item: item[1]))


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
        f"{second} against {first}, {metric}": compare(
            [scores[first][q.id][metric] for q in questions],
            [scores[second][q.id][metric] for q in questions],
        )
        for first, second in PAIRS
        for metric in ("reciprocal_rank", "recall@8")
    }
    print()
    for name, result in comparisons.items():
        print(f"{name}: {result}")

    # Could a minimum score stop questions that have no answer? Only if these do not overlap.
    relevance = {
        "with an answer": best_scores(library, [q.question for q in questions]),
        "without an answer": best_scores(library, load_unanswerable_questions()),
    }
    print()
    for name, values in relevance.items():
        low, high = min(values.values()), max(values.values())
        print(f"best reranker score, questions {name}: from {low:.1f} to {high:.1f}")

    settings = get_settings()
    report = {
        "time": datetime.now(UTC).isoformat(timespec="seconds"),
        "settings": {
            "embedding_model": embeddings.MODEL_NAME,
            "chunk_tokens": settings.chunk_tokens,
            "chunk_overlap_tokens": settings.chunk_overlap_tokens,
            "search_candidates": settings.search_candidates,
            "rrf_constant": settings.rrf_constant,
            "rerank_candidates": settings.rerank_candidates,
        },
        "extra_files": options.extra_files if options.extra else 0,
        "chunks": len(library),
        "summary": summary,
        "comparisons": comparisons,
        "best_reranker_scores": relevance,
        "questions": [
            {"id": q.id, "question": q.question} | {m: scores[m][q.id] for m in METHODS}
            for q in questions
        ],
    }
    target = FOLDER / "results" / f"{datetime.now(UTC):%Y%m%d-%H%M%S}-search.json"
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", "utf-8")
    print(f"\nSaved in {target}")


if __name__ == "__main__":
    main()
