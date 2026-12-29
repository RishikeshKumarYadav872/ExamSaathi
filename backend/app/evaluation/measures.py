"""Turns search results and answers into numbers. Only calculations: no model, no database."""

import math
import random
import re
import statistics
from collections.abc import Callable, Sequence
from typing import Literal

from pydantic import BaseModel

from app.evaluation.dataset import Evidence, Question, Split
from app.evaluation.library import Method
from app.repositories.chunks import SearchHit
from app.services.answering import AnswerStatus

SPLITS: tuple[Split, ...] = ("test", "development")
# The four setups that we compare. Everything else is the same.
METHODS: tuple[Method, ...] = ("vector", "keywords", "hybrid", "hybrid+")
PAIRS: tuple[tuple[Method, Method], ...] = (
    ("vector", "keywords"),
    ("vector", "hybrid"),
    ("hybrid", "hybrid+"),
    ("vector", "hybrid+"),
)
# Gemini reads 8 passages.
DEPTH = 8

# US dollars for one million tokens (input, output), checked in December 2026.
PRICES = {"gemini-3.5-flash-lite": (0.30, 2.50), "gemini-helium": (1.50, 7.50)}


class SearchScore(BaseModel):
    """One question, searched with one method."""

    recall_1: float
    recall_3: float
    recall_5: float
    recall_8: float
    precision_3: float
    precision_8: float
    reciprocal_rank: float
    milliseconds: float


class JudgeScores(BaseModel):
    """The four RAGAS measures, from 0 to 1. Empty: not possible for this question."""

    faithfulness: float | None = None
    answer_relevancy: float | None = None
    context_precision: float | None = None
    context_recall: float | None = None
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0


class AnswerScore(BaseModel):
    understood_as: str
    status: AnswerStatus
    text: str
    citations: list[str]
    problems: list[str]
    milliseconds: float
    model: str | None
    input_tokens: int
    output_tokens: int
    judge: JudgeScores | None = None


type SearchScores = dict[Method, SearchScore]


# --- One question ---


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


def score_search(
    evidence: Sequence[Evidence], passages: Sequence[SearchHit], milliseconds: float
) -> SearchScore:
    at = {depth: score_retrieval(evidence, passages[:depth]) for depth in (1, 3, 5, DEPTH)}
    return SearchScore(
        recall_1=at[1]["recall"],
        recall_3=at[3]["recall"],
        recall_5=at[5]["recall"],
        recall_8=at[8]["recall"],
        precision_3=at[3]["precision"],
        precision_8=at[8]["precision"],
        reciprocal_rank=at[8]["reciprocal_rank"],
        milliseconds=milliseconds,
    )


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


# --- All questions ---


class Latency(BaseModel):
    average_ms: float
    # 95 of 100 were faster than this.
    p95_ms: float


class MethodSummary(BaseModel):
    recall_1: float
    recall_3: float
    recall_5: float
    recall_8: float
    precision_3: float
    precision_8: float
    reciprocal_rank: float
    latency: Latency


class Comparison(BaseModel):
    """Question by question: is the second method better, and could that be luck?"""

    first: Method
    second: Method
    measure: Literal["recall_8", "reciprocal_rank"]
    better: int
    worse: int
    difference: float
    # If this contains 0, the difference may be only luck.
    interval_95: tuple[float, float]


class SearchSummary(BaseModel):
    split: Split
    questions: int
    methods: dict[Method, MethodSummary]
    comparisons: list[Comparison]


class Share(BaseModel):
    """For example 27 of 30, and in which range the true value probably is."""

    count: int
    of: int
    interval_95: tuple[float, float]


class JudgeMean(BaseModel):
    mean: float
    questions: int


class AnswerSummary(BaseModel):
    split: Split
    questions: int
    without_problems: Share
    # Did it refuse exactly when it should? A system that always refuses is wrong in
    # "wrongly_refused", and one that never refuses in "wrongly_answered".
    right_to_answer_or_refuse: Share
    wrongly_answered: Share | None
    wrongly_refused: Share | None
    # None: not measured.
    faithfulness: JudgeMean | None
    answer_relevancy: JudgeMean | None
    context_precision: JudgeMean | None
    context_recall: JudgeMean | None
    latency: Latency
    average_input_tokens: float
    average_output_tokens: float
    # For all questions together, in US dollars. None: we do not know the price of the model.
    answer_cost: float | None
    judge_cost: float | None


class Summary(BaseModel):
    """Only one of the two lists is filled."""

    search: list[SearchSummary] = []
    answers: list[AnswerSummary] = []


def summarize_search(rows: Sequence[tuple[Question, SearchScores]]) -> Summary:
    summaries = []
    for split in SPLITS:
        scores = [score for question, score in rows if question.split == split]
        if not scores:
            continue
        summaries.append(
            SearchSummary(
                split=split,
                questions=len(scores),
                methods={m: _summarize_method([score[m] for score in scores]) for m in METHODS},
                comparisons=[
                    _compare_methods(scores, first, second, measure)
                    for first, second in PAIRS
                    for measure in ("reciprocal_rank", "recall_8")
                ],
            )
        )
    return Summary(search=summaries)


def _summarize_method(scores: Sequence[SearchScore]) -> MethodSummary:
    def mean(value: Callable[[SearchScore], float]) -> float:
        return statistics.mean(map(value, scores))

    return MethodSummary(
        recall_1=mean(lambda s: s.recall_1),
        recall_3=mean(lambda s: s.recall_3),
        recall_5=mean(lambda s: s.recall_5),
        recall_8=mean(lambda s: s.recall_8),
        precision_3=mean(lambda s: s.precision_3),
        precision_8=mean(lambda s: s.precision_8),
        reciprocal_rank=mean(lambda s: s.reciprocal_rank),
        latency=_latency([s.milliseconds for s in scores]),
    )


def _compare_methods(
    scores: Sequence[SearchScores],
    first: Method,
    second: Method,
    measure: Literal["recall_8", "reciprocal_rank"],
) -> Comparison:
    result = compare(
        [getattr(score[first], measure) for score in scores],
        [getattr(score[second], measure) for score in scores],
    )
    return Comparison(first=first, second=second, measure=measure, **result)


def compare(
    first: Sequence[float], second: Sequence[float]
) -> dict[str, float | tuple[float, float]]:
    """The interval comes from drawing the questions again many times (bootstrap)."""
    differences = [b - a for a, b in zip(first, second, strict=True)]
    rng = random.Random(1)  # noqa: S311 - for statistics, not for security
    means = sorted(statistics.mean(rng.choices(differences, k=len(first))) for _ in range(5000))
    return {
        "better": sum(d > 0 for d in differences),
        "worse": sum(d < 0 for d in differences),
        "difference": round(statistics.mean(differences), 3),
        "interval_95": (round(means[124], 3), round(means[4875], 3)),
    }


def summarize_answers(rows: Sequence[tuple[Question, AnswerScore]]) -> Summary:
    summaries = []
    for split in SPLITS:
        chosen = [(question, score) for question, score in rows if question.split == split]
        if chosen:
            summaries.append(_summarize_split(split, chosen))
    return Summary(answers=summaries)


def _summarize_split(split: Split, rows: Sequence[tuple[Question, AnswerScore]]) -> AnswerSummary:
    scores = [score for _, score in rows]
    judged = [score.judge for score in scores if score.judge]
    absent = [s.status == "not_found" for q, s in rows if q.status == "not_found"]
    present = [s.status == "not_found" for q, s in rows if q.status != "not_found"]
    refused_rightly, refused_wrongly = sum(absent), sum(present)
    return AnswerSummary(
        split=split,
        questions=len(rows),
        without_problems=share(sum(not s.problems for s in scores), len(rows)),
        right_to_answer_or_refuse=share(
            refused_rightly + len(present) - refused_wrongly, len(rows)
        ),
        wrongly_answered=share(len(absent) - refused_rightly, len(absent)) if absent else None,
        wrongly_refused=share(refused_wrongly, len(present)) if present else None,
        faithfulness=_judge_mean([j.faithfulness for j in judged]),
        answer_relevancy=_judge_mean([j.answer_relevancy for j in judged]),
        context_precision=_judge_mean([j.context_precision for j in judged]),
        context_recall=_judge_mean([j.context_recall for j in judged]),
        latency=_latency([s.milliseconds for s in scores]),
        average_input_tokens=statistics.mean(s.input_tokens for s in scores),
        average_output_tokens=statistics.mean(s.output_tokens for s in scores),
        answer_cost=cost(scores),
        judge_cost=cost(judged),
    )


def share(count: int, of: int) -> Share:
    """With the Wilson interval, which also works for few questions and for 30 of 30."""
    z = 1.96
    p = count / of
    middle = p + z * z / (2 * of)
    distance = z * math.sqrt(p * (1 - p) / of + z * z / (4 * of * of))
    scale = 1 + z * z / of
    low, high = (middle - distance) / scale, (middle + distance) / scale
    return Share(count=count, of=of, interval_95=(round(max(low, 0), 3), round(min(high, 1), 3)))


def _judge_mean(values: Sequence[float | None]) -> JudgeMean | None:
    known = [value for value in values if value is not None]
    return JudgeMean(mean=statistics.mean(known), questions=len(known)) if known else None


def _latency(milliseconds: Sequence[float]) -> Latency:
    ordered = sorted(milliseconds)
    return Latency(
        average_ms=statistics.mean(ordered),
        p95_ms=ordered[math.ceil(0.95 * len(ordered)) - 1],
    )


def cost(calls: Sequence[AnswerScore | JudgeScores]) -> float | None:
    """What these tokens cost in the paid tier. None if nothing was used, or no price is known."""
    used = [call for call in calls if call.model]
    if not used or any(call.model not in PRICES for call in used):
        return None
    total = 0.0
    for call in used:
        input_price, output_price = PRICES[call.model or ""]
        total += call.input_tokens * input_price + call.output_tokens * output_price
    return total / 1_000_000
