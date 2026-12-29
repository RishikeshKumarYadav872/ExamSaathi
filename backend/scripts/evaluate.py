"""Measures how well we find passages, answer questions and check statements.

    uv run python scripts/evaluate.py                    # Everything. Needs a key.
    uv run python scripts/evaluate.py --retrieval-only   # Free, and nothing leaves your PC.

It needs no database: it cleans, splits, embeds and ranks the documents with the app's own
code, and only compares vectors and counts words here instead of in PostgreSQL. The documents
were written for this project, so sending them to Gemini is fine.
"""

import argparse
import json
import re
import statistics
import subprocess
import sys
import time
import uuid
from collections import Counter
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
from app.ingestion.words import split_words  # noqa: E402
from app.providers import embeddings  # noqa: E402
from app.providers.llm import LanguageModel, LlmUnavailable, get_llm  # noqa: E402
from app.repositories.chunks import SearchHit, WordMatch  # noqa: E402
from app.services.answering import AnswerStatus, write_answer  # noqa: E402
from app.services.model_calls import Usage  # noqa: E402
from app.services.ranking import best_first, bm25, fuse  # noqa: E402
from app.services.search import rerank  # noqa: E402
from app.services.sources import DOCUMENTS  # noqa: E402
from app.services.steps import run  # noqa: E402
from app.services.understanding import ChatLine, understand  # noqa: E402
from app.services.verification import Statement, check, locate  # noqa: E402

FOLDER = Path(__file__).parents[1] / "evaluation"

# "+": with the reranker.
Method = Literal["vector", "keywords", "hybrid", "vector+", "hybrid+"]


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
        "agreement",
        "follow_up",
        "malicious",
    ]
    history: list[ChatLine] = []
    question: str
    standalone: str | None = None
    expected: str
    status: AnswerStatus
    must_include: list[list[str]] = []
    must_not_include: list[str] = []
    evidence: list[Evidence]


class Dataset(Strict):
    version: str
    note: str
    questions: list[Question]


class Case(Strict):
    """A statement with a real quote, to test the checker without the writer."""

    id: str
    part: str
    statement: str
    document: str
    quote: str
    supported: bool
    conflict: bool


class Cases(Strict):
    version: str
    note: str
    cases: list[Case]


def load_cases() -> list[Case]:
    return Cases.model_validate_json((FOLDER / "statements.json").read_text("utf-8")).cases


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
        self._words = [Counter(split_words(chunk.content)) for _, chunk in self._chunks]
        self._lengths = [chunk.token_count for _, chunk in self._chunks]
        # Always the same IDs, so ties always end in the same way.
        self._ids = [uuid.uuid5(uuid.NAMESPACE_URL, str(i)) for i in range(len(self._chunks))]

    def __len__(self) -> int:
        return len(self._chunks)

    def search(self, question: str, limit: int, method: Method | None = None) -> list[SearchHit]:
        """Without a method: the one that the app uses."""
        settings = get_settings()
        if method is None:
            method = "hybrid" if settings.keyword_search else "vector"
            if settings.rerank_candidates:
                method = "hybrid+" if settings.keyword_search else "vector+"
        # The vectors have length 1, so this product is the cosine similarity.
        similarity = self._vectors @ embeddings.embed_query(question)
        rankings = []
        if method != "keywords":
            closest = np.argsort(-similarity, kind="stable")[: settings.search_candidates]
            rankings.append([self._ids[i] for i in closest])
        if method in ("keywords", "hybrid", "hybrid+"):
            scores = bm25(
                self._count_words(question),
                total_chunks=len(self),
                average_length=statistics.mean(self._lengths),
            )
            rankings.append(best_first(scores, settings.search_candidates))
        candidates = settings.rerank_candidates if method.endswith("+") else 0
        order = fuse(rankings, settings.rrf_constant)[: max(limit, candidates)]
        chosen = [self._ids.index(id_) for id_ in order]
        hits = [self._hit(i, float(similarity[i])) for i in chosen]
        return (rerank(question, hits, candidates) if candidates else hits)[:limit]

    def everything(self) -> list[SearchHit]:
        return [self._hit(i, 0) for i in range(len(self))]

    def _hit(self, index: int, similarity: float) -> SearchHit:
        name, chunk = self._chunks[index]
        document_id = uuid.uuid5(uuid.NAMESPACE_URL, name)
        return SearchHit(document_id, name, chunk.page_number, chunk.content, similarity)

    def _count_words(self, question: str) -> list[WordMatch]:
        return [
            WordMatch(id_, length, word, words[word])
            for id_, length, words in zip(self._ids, self._lengths, self._words, strict=True)
            for word in set(split_words(question))
            if word in words
        ]


def contains(passage: SearchHit, evidence: Evidence) -> bool:
    return (
        passage.document_name == evidence.document
        and passage.page_number == evidence.page
        and _flat(evidence.quote) in _flat(passage.content)
    )


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).lower()


def score_retrieval(
    evidence: Sequence[Evidence], passages: Sequence[SearchHit]
) -> dict[str, float]:
    found = [e for e in evidence if any(contains(p, e) for p in passages)]
    useful = [any(contains(p, e) for e in evidence) for p in passages]
    return {
        "recall": len(found) / len(evidence),
        # Keyword search can find nothing at all.
        "precision": sum(useful) / len(passages) if passages else 0.0,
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


def prepare(case: Case, passages: Sequence[SearchHit]) -> Statement:
    for number, passage in enumerate(passages, start=1):
        if passage.document_name == case.document:
            evidence = locate(passages, number, case.quote)
            if evidence:
                return Statement(case.statement, [evidence])
    raise ValueError(f"The quote of {case.id} is not in the passages.")


def run_cases(llm: LanguageModel, library: Library, limit: int, pause: float) -> dict[str, Any]:
    """Two opposite mistakes: letting wrong statements through, and removing good ones."""
    rows: list[dict[str, Any]] = []
    for case in load_cases():
        time.sleep(pause)
        passages = library.search(case.part, limit)
        statement = prepare(case, passages)
        try:
            checked = check(llm, Usage(), [case.part], [statement], passages, DOCUMENTS)
        except LlmUnavailable:
            rows.append({"id": case.id, "result": "no reply from the service"})
            continue
        kept, conflict = bool(checked.statements), bool(checked.conflicts)
        result = "ok"
        if kept != case.supported:
            result = "wrongly accepted" if kept else "wrongly removed"
        elif conflict != case.conflict:
            result = "false conflict" if conflict else "missed conflict"
        rows.append({"id": case.id, "result": result})
        print(f"[{result}] {case.id}: {case.statement}")
    results = [row["result"] for row in rows]
    return {
        "summary": {name: results.count(name) for name in sorted(set(results))},
        "cases": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retrieval-only", action="store_true", help="do not use Gemini")
    parser.add_argument("--pause", type=float, default=10, help="seconds between questions")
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
        row: dict[str, Any] = {"id": question.id, "type": question.type}
        # Without a language model, nobody can complete a follow-up question.
        passages = library.search(question.standalone or question.question, limit)
        if llm is not None:
            time.sleep(options.pause if number else 0)  # Free keys allow few calls per minute.
            started = time.monotonic()
            usage = Usage()
            try:
                understood = understand(llm, usage, question.question, question.history)
                passages = library.search(understood.question, limit)
                answer = run(write_answer(llm, usage, understood, passages, DOCUMENTS))
            except LlmUnavailable:
                row["problems"] = ["no answer from the service"]
            else:
                row |= {
                    "understood_as": understood.question,
                    "parts": understood.parts,
                    "status": answer.status,
                    "answer": answer.text,
                    "problems": check_answer(question, answer.status, answer.text),
                    "citations": [
                        f"{c.document_name}, page {c.page_number}" for c in answer.citations
                    ],
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                    "seconds": round(time.monotonic() - started, 2),
                }
            print(f"[{'; '.join(row['problems']) or 'ok'}] {question.id}: {question.question}")
            print(f"    {row.get('answer', '-')}\n")
        if question.evidence:
            row |= score_retrieval(question.evidence, passages)
        rows.append(row)

    checker = None if llm is None else run_cases(llm, library, limit, options.pause)
    summary = summarize(dataset, rows)
    if checker is not None:
        summary["checker"] = checker["summary"]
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
            "keyword_search": settings.keyword_search,
            "search_candidates": settings.search_candidates,
            "rrf_constant": settings.rrf_constant,
            "rerank_candidates": settings.rerank_candidates,
            "language_model": None if llm is None else settings.gemini_model,
        },
        "summary": summary,
        "questions": rows,
        "checker": checker,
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
    present = [row["status"] for question, row in answered if question.status != "not_found"]
    return summary | {
        "questions_without_problems": f"{sum(not r['problems'] for r in rows)} of {len(rows)}",
        "service_errors": len(rows) - len(answered),
        # Two opposite mistakes. A system that always refuses would be perfect in the first.
        "answered_but_should_refuse": f"{len(absent) - absent.count('not_found')} of {len(absent)}",
        "refused_but_answer_exists": f"{present.count('not_found')} of {len(present)}",
        "median_seconds": statistics.median(row["seconds"] for _, row in answered),
        "input_tokens": sum(row["input_tokens"] for _, row in answered),
        "output_tokens": sum(row["output_tokens"] for _, row in answered),
    }


if __name__ == "__main__":
    main()
