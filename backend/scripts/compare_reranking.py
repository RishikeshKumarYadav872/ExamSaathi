"""Compares ways of using the reranker. Free, and nothing leaves your PC.

    uv run python scripts/compare_reranking.py
    uv run python scripts/compare_reranking.py --extra ../frontend/node_modules/next/dist/docs

"alone": the model decides the order of the best results. "together": its order and the order
of the search are combined. The number says how many results the model reads.
"""

import argparse
import json
import random
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.evaluation.dataset import FOLDER, load_documents  # noqa: E402
from app.evaluation.library import Library  # noqa: E402
from app.evaluation.measures import compare, score_retrieval  # noqa: E402
from app.providers import reranker  # noqa: E402
from app.repositories.chunks import SearchHit  # noqa: E402
from app.services.ranking import fuse  # noqa: E402
from scripts.compare_search import load_extra, load_search_questions  # noqa: E402

READ_BY_GEMINI = 8
CODES = 40


def orders(library: Library, question: str) -> dict[str, list[SearchHit]]:
    hits = library.search(question, 20, "hybrid")
    scores = reranker.score(question, [hit.content for hit in hits])
    search = list(range(len(hits)))
    result = {"search": search}
    for count in (10, 20):
        model = sorted(search[:count], key=lambda i: -scores[i]) + search[count:]
        result[f"alone {count}"] = model
        result[f"together {count}"] = fuse([model, search], get_settings().rrf_constant)
    return {name: [hits[i] for i in order] for name, order in result.items()}


def compare_questions(library: Library) -> dict[str, object]:
    questions = load_search_questions()
    rows: dict[str, list[dict[str, float]]] = {}
    for question in questions:
        for name, hits in orders(library, question.question).items():
            read = score_retrieval(question.evidence, hits[:READ_BY_GEMINI])
            top = score_retrieval(question.evidence, hits[:3])
            rows.setdefault(name, []).append(
                {
                    "recall@3": top["recall"],
                    "recall@8": read["recall"],
                    "reciprocal_rank": read["reciprocal_rank"],
                }
            )
    result: dict[str, object] = {}
    for name, scores in rows.items():
        means = {key: round(statistics.mean(row[key] for row in scores), 3) for key in scores[0]}
        for kind in ("exact", "reworded"):
            values = [
                row["reciprocal_rank"]
                for row, question in zip(scores, questions, strict=True)
                if question.type == kind
            ]
            means[f"reciprocal_rank {kind}"] = round(statistics.mean(values), 3)
        against = {
            key: compare([row[key] for row in rows["search"]], [row[key] for row in scores])
            for key in ("recall@3", "reciprocal_rank")
        }
        result[name] = {"means": means, "against the search alone": against}
        print(f"{name:12} " + "  ".join(f"{key} {value:.3f}" for key, value in means.items()))
        if name != "search":
            print("".join(f"{'':14}{key}: {value}\n" for key, value in against.items()), end="")
    return result


def compare_codes() -> dict[str, object]:
    """Pages that differ only in a code. How often does Gemini get to read the right one?"""
    rng = random.Random(3)  # noqa: S311 - for a test, not for security
    codes = rng.sample(range(10, 99), CODES)
    parts = ["fan", "lamp", "pump", "probe", "motor", "valve", "sensor", "screen"]
    pages = [
        f"Error E-{code}: the {rng.choice(parts)} is not connected."
        " Check it and start the device again."
        for code in codes
    ]
    library = Library({"manual": pages})
    result: dict[str, object] = {}
    for template in ("What does error E-{} mean?", "E{}"):
        found: dict[str, int] = {}
        for page, code in enumerate(codes, start=1):
            for name, hits in orders(library, template.format(code)).items():
                read = [hit.page_number for hit in hits[:READ_BY_GEMINI]]
                found[name] = found.get(name, 0) + (page in read)
        result[template] = found
        print(f'"{template}": right page among the best {READ_BY_GEMINI}, of {CODES}: {found}')
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extra", type=Path, help="folder with Markdown files to add")
    options = parser.parse_args()
    documents = load_documents()
    if options.extra:
        documents |= load_extra(options.extra, 150)
    library = Library(documents)
    print(f"{len(library)} chunks\n")
    report = {
        "time": datetime.now(UTC).isoformat(timespec="seconds"),
        "chunks": len(library),
        "reranker": reranker.MODEL_NAME,
        "questions": compare_questions(library),
        "codes": compare_codes(),
    }
    target = FOLDER / "results" / f"{datetime.now(UTC):%Y%m%d-%H%M%S}-reranking.json"
    target.write_text(json.dumps(report, indent=2) + "\n", "utf-8")
    print(f"\nSaved in {target}")


if __name__ == "__main__":
    main()
