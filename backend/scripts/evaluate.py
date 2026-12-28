"""Measures how well we find passages and answer questions, with a small set of questions.

    uv run python scripts/evaluate.py                    # Search and answers. Needs a key.
    uv run python scripts/evaluate.py --retrieval-only   # Free, and nothing leaves your PC.

It needs no database: it cleans, splits and embeds the documents with the app's own code, and
compares the vectors here instead of in PostgreSQL. The documents were written for this
project, so sending them to Gemini is fine.
"""

import argparse
import json
import re
import statistics
import subprocess
import sys
import time
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.core.errors import AppError  # noqa: E402
from app.ingestion.chunk import split_pages  # noqa: E402
from app.ingestion.clean import clean_pages  # noqa: E402
from app.providers import embeddings  # noqa: E402
from app.providers.llm import LlmUnavailable, get_llm  # noqa: E402
from app.repositories.chunks import SearchHit  # noqa: E402
from app.services.answering import AnswerStatus, write_answer  # noqa: E402

FOLDER = Path(__file__).parents[1] / "evaluation"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(Strict):
    document: str
    page: int
    quote: str


class Question(Strict):
    id: str
    type: Literal[
        "one_chunk",
        "several_chunks",
        "several_documents",
        "conflict",
        "absent",
        "partial",
        "malicious",
    ]
    question: str
    expected: str
    status: AnswerStatus
    must_include: list[list[str]] = []
    must_not_include: list[str] = []
    evidence: list[Evidence]


class Dataset(Strict):
    version: str
    note: str
    questions: list[Question]


def load_dataset() -> Dataset:
    return Dataset.model_validate_json((FOLDER / "questions.json").read_text("utf-8"))


def load_documents() -> dict[str, list[str]]:
    """The pages of each document."""
    return {
        path.stem: path.read_text("utf-8").split("=== page ===\n")
        for path in sorted((FOLDER / "documents").glob("*.txt"))
    }


class Library:
    """All documents in memory, searched in the same way as in the app."""

    def __init__(self, documents: dict[str, list[str]]) -> None:
        self._chunks = [
            (name, chunk)
            for name, pages in documents.items()
            for chunk in split_pages(clean_pages(pages))
        ]
        self._vectors = embeddings.embed_passages([chunk.content for _, chunk in self._chunks])

    def __len__(self) -> int:
        return len(self._chunks)

    def search(self, question: str, limit: int) -> list[SearchHit]:
        # The vectors have length 1, so this product is the cosine similarity.
        similarity = self._vectors @ embeddings.embed_query(question)
        best = np.argsort(-similarity, kind="stable")[:limit]
        return [
            SearchHit(
                document_id=uuid.uuid5(uuid.NAMESPACE_URL, self._chunks[i][0]),
                document_name=self._chunks[i][0],
                page_number=self._chunks[i][1].page_number,
                content=self._chunks[i][1].content,
                similarity=float(similarity[i]),
            )
            for i in best
        ]


def contains(passage: SearchHit, evidence: Evidence) -> bool:
    return (
        passage.document_name == evidence.document
        and passage.page_number == evidence.page
        and _flat(evidence.quote) in _flat(passage.content)
    )


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).lower()


def score_retrieval(question: Question, passages: Sequence[SearchHit]) -> dict[str, float]:
    found = [e for e in question.evidence if any(contains(p, e) for p in passages)]
    useful = [any(contains(p, e) for e in question.evidence) for p in passages]
    return {
        "recall": len(found) / len(question.evidence),
        "precision": sum(useful) / len(passages),
        "reciprocal_rank": 1 / (useful.index(True) + 1) if any(useful) else 0.0,
    }


def check_answer(question: Question, status: AnswerStatus, text: str) -> list[str]:
    """What is wrong with this answer. Simple word checks: read the answers yourself too."""
    if status != question.status:
        return [f"{status} instead of {question.status}"]
    if status == "not_found":
        return []
    answer = _flat(text)
    problems = [
        f"missing: {' / '.join(words)}"
        for words in question.must_include
        if not any(_flat(word) in answer for word in words)
    ]
    return problems + [
        f"must not say: {word}" for word in question.must_not_include if _flat(word) in answer
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retrieval-only", action="store_true", help="do not use Gemini")
    parser.add_argument("--pause", type=float, default=4, help="seconds between questions")
    options = parser.parse_args()
    settings = get_settings()
    dataset = load_dataset()
    limit = settings.answer_passages
    library = Library(load_documents())
    print(f"{len(dataset.questions)} questions, {len(library)} chunks, best {limit} passages\n")
    try:
        llm = None if options.retrieval_only else get_llm()
    except AppError:
        sys.exit("No GEMINI_API_KEY in .env. Add one, or use --retrieval-only.")

    rows: list[dict[str, Any]] = []
    for number, question in enumerate(dataset.questions):
        passages = library.search(question.question, limit)
        row: dict[str, Any] = {"id": question.id, "type": question.type}
        if question.evidence:
            row |= score_retrieval(question, passages)
        if llm is not None:
            time.sleep(options.pause if number else 0)  # Free keys allow few calls per minute.
            started = time.monotonic()
            try:
                answer = write_answer(llm, question.question, passages)
            except LlmUnavailable:
                row["problems"] = ["no answer from the service"]
            else:
                row |= {
                    "status": answer.status,
                    "answer": answer.text,
                    "problems": check_answer(question, answer.status, answer.text),
                    "input_tokens": answer.input_tokens,
                    "output_tokens": answer.output_tokens,
                    "seconds": round(time.monotonic() - started, 2),
                }
            print(f"[{'; '.join(row['problems']) or 'ok'}] {question.id}: {question.question}")
            print(f"    {row.get('answer', '-')}\n")
        rows.append(row)

    summary = summarize(dataset, rows)
    print(json.dumps(summary, indent=2))
    commit = ["git", "rev-parse", "--short", "HEAD"]
    result = {
        "time": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": subprocess.run(commit, capture_output=True, text=True).stdout.strip(),  # noqa: S603
        "dataset": dataset.version,
        "settings": {
            "embedding_model": embeddings.MODEL_NAME,
            "chunk_tokens": settings.chunk_tokens,
            "chunk_overlap_tokens": settings.chunk_overlap_tokens,
            "answer_passages": limit,
            "language_model": None if llm is None else settings.gemini_model,
        },
        "summary": summary,
        "questions": rows,
    }
    target = FOLDER / "results" / f"{datetime.now(UTC):%Y%m%d-%H%M%S}.json"
    target.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", "utf-8")
    print(f"\nSaved in {target}")


def summarize(dataset: Dataset, rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    searched = [row for row in rows if "recall" in row]
    summary: dict[str, Any] = {
        name: round(statistics.mean(row[name] for row in searched), 3)
        for name in ("recall", "precision", "reciprocal_rank")
    }
    answered = [
        (question, row)
        for question, row in zip(dataset.questions, rows, strict=True)
        if "status" in row
    ]
    if not answered:
        return summary
    absent = [row["status"] for question, row in answered if question.status == "not_found"]
    present = [row["status"] for question, row in answered if question.status == "answered"]
    return summary | {
        "questions_without_problems": f"{sum(not r['problems'] for r in rows)} of {len(rows)}",
        "service_errors": len(rows) - len(answered),
        # Two opposite mistakes. A system that always refuses would be perfect in the first.
        "answered_but_should_refuse": f"{absent.count('answered')} of {len(absent)}",
        "refused_but_answer_exists": f"{present.count('not_found')} of {len(present)}",
        "median_seconds": statistics.median(row["seconds"] for _, row in answered),
        "input_tokens": sum(row["input_tokens"] for _, row in answered),
        "output_tokens": sum(row["output_tokens"] for _, row in answered),
    }


if __name__ == "__main__":
    main()
