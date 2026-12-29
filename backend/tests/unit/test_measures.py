"""The formulas, with small examples that can be checked by hand."""

from typing import Any

import pytest

from app.evaluation.dataset import Evidence, Question, load_dataset
from app.evaluation.measures import (
    METHODS,
    AnswerScore,
    JudgeScores,
    SearchScore,
    compare,
    cost,
    score_search,
    share,
    summarize_answers,
    summarize_search,
)
from app.repositories.chunks import SearchHit
from tests.unit.test_evaluation import _hit

QUESTIONS = {question.id: question for question in load_dataset().questions}


def _search_score(rank: float, **changes: float) -> SearchScore:
    values = dict.fromkeys(SearchScore.model_fields, rank)
    return SearchScore.model_validate(values | {"milliseconds": 10} | changes)


def _answer(status: str = "answered", **changes: Any) -> AnswerScore:
    values = {
        "understood_as": "?",
        "status": status,
        "text": "",
        "citations": [],
        "problems": [],
        "milliseconds": 1000,
        "model": "gemini-3.5-flash-lite",
        "input_tokens": 1000,
        "output_tokens": 100,
    }
    return AnswerScore.model_validate(values | changes)


def test_search_is_scored_at_every_depth() -> None:
    evidence = [
        Evidence(document="a", page=1, quote="one"),
        Evidence(document="b", page=2, quote="two"),
    ]
    wrong = _hit("c", 1, "one two")
    one, two = _hit("a", 1, "one"), _hit("b", 2, "two")
    passages: list[SearchHit] = [wrong, one, wrong, wrong, two]
    late = score_search(evidence, [wrong, one, wrong, wrong, wrong, two, wrong, wrong, two], 1)
    assert (late.recall_3, late.recall_5, late.recall_8, late.precision_8) == (0.5, 0.5, 1, 0.25)
    score = score_search(evidence, passages, 12.5)
    assert (score.recall_1, score.recall_3, score.recall_5, score.recall_8) == (0, 0.5, 1, 1)
    assert score.precision_3 == pytest.approx(1 / 3)
    assert score.precision_8 == pytest.approx(2 / 5)  # Only five passages were found.
    assert score.reciprocal_rank == 0.5
    assert score.milliseconds == 12.5


def test_search_summary_keeps_the_two_groups_apart() -> None:
    test = [q for q in QUESTIONS.values() if q.split == "test"][:4]
    development = QUESTIONS["one-1"]
    rows = [(q, {m: _search_score(0.5) for m in METHODS}) for q in test]
    for question_number, (_, scores) in enumerate(rows):
        scores["hybrid"] = _search_score(1, milliseconds=10 * (question_number + 1))
    rows.append((development, {m: _search_score(0) for m in METHODS}))

    first, second = summarize_search(rows).search
    assert (first.split, first.questions, second.split, second.questions) == (
        "test",
        4,
        "development",
        1,
    )
    assert first.methods["vector"].recall_8 == 0.5
    different = _search_score(0, recall_1=0.1, recall_3=0.3, recall_5=0.5, recall_8=0.8)
    (only,) = summarize_search([(development, dict.fromkeys(METHODS, different))]).search
    means = only.methods["keywords"]
    assert (means.recall_1, means.recall_3, means.recall_5, means.recall_8) == (0.1, 0.3, 0.5, 0.8)
    assert {(c.better, c.worse) for c in only.comparisons} == {(0, 0)}
    assert first.methods["hybrid"].reciprocal_rank == 1
    assert first.methods["hybrid"].latency.average_ms == 25
    assert first.methods["hybrid"].latency.p95_ms == 40
    assert second.methods["hybrid"].recall_8 == 0
    against_vector = next(c for c in first.comparisons if (c.first, c.second) == METHODS[::2])
    assert (against_vector.better, against_vector.worse) == (4, 0)
    assert against_vector.difference == 0.5
    against_hybrid = next(c for c in first.comparisons if c.first == "hybrid")
    assert (against_hybrid.better, against_hybrid.worse) == (0, 4)


def test_answer_summary_counts_both_opposite_mistakes() -> None:
    absent = [q for q in QUESTIONS.values() if q.id.startswith("test-absent")]
    present = [q for q in QUESTIONS.values() if q.id.startswith("test-one")]
    rows: list[tuple[Question, AnswerScore]] = [
        (absent[0], _answer("not_found")),
        (absent[1], _answer("answered", problems=["wrong"])),
        (present[0], _answer("not_found", problems=["wrong"])),
        (present[1], _answer("answered", problems=["missing: 40"], milliseconds=3000)),
        # Another status than expected, but it did not refuse. That is a different mistake.
        (present[2], _answer("partial")),
        (absent[2], _answer("answered", problems=["wrong"])),
    ]
    (summary,) = summarize_answers(rows).answers
    assert (summary.without_problems.count, summary.without_problems.of) == (2, 6)
    right = summary.right_to_answer_or_refuse
    assert (right.count, right.of) == (3, 6)
    assert summary.wrongly_answered and summary.wrongly_refused
    assert (summary.wrongly_answered.count, summary.wrongly_answered.of) == (2, 3)
    assert (summary.wrongly_refused.count, summary.wrongly_refused.of) == (1, 3)
    assert summary.latency.average_ms == pytest.approx(8000 / 6)
    assert summary.average_input_tokens == 1000
    assert summary.average_output_tokens == 100


def test_what_was_not_measured_stays_empty() -> None:
    present = QUESTIONS["test-one-1"]
    (summary,) = summarize_answers([(present, _answer())]).answers
    assert summary.faithfulness is None
    assert summary.context_recall is None
    assert summary.judge_cost is None
    assert summary.wrongly_answered is None  # No question of this group should be refused.


def test_grades_are_averaged_only_over_graded_questions() -> None:
    graded = _answer(judge=JudgeScores(faithfulness=0.5, context_recall=1))
    more = _answer(judge=JudgeScores(faithfulness=0, context_recall=None))
    questions = [QUESTIONS["test-one-1"], QUESTIONS["test-one-2"], QUESTIONS["test-one-3"]]
    (summary,) = summarize_answers(
        list(zip(questions, [graded, more, _answer()], strict=True))
    ).answers
    assert summary.faithfulness and summary.context_recall
    assert (summary.faithfulness.mean, summary.faithfulness.questions) == (
        0.25,
        2,
    )  # 0 is a grade, too.
    assert (summary.context_recall.mean, summary.context_recall.questions) == (1, 1)


def test_cost_uses_the_price_of_each_model() -> None:
    answers = [_answer(), _answer()]
    # 2000 x $0.30 and 200 x $2.50 for a million tokens.
    assert cost(answers) == pytest.approx(0.0011)
    assert cost([JudgeScores(model="gemini-helium", input_tokens=1_000_000)]) == 1.5
    assert cost([*answers, _answer(model="something-new")]) is None
    assert cost([]) is None
    assert cost([JudgeScores()]) is None


def test_one_slow_answer_in_twenty_is_not_the_usual_time() -> None:
    present = QUESTIONS["test-one-1"]
    rows = [(present, _answer(milliseconds=ms)) for ms in [*range(1, 20), 9000]]
    (summary,) = summarize_answers(rows).answers
    assert summary.latency.p95_ms == 19


def test_the_interval_is_as_wide_as_theory_says() -> None:
    # 100 differences of +1 or -1: the mean has a standard error of 0.1, so 1.96 x 0.1 each way.
    interval = compare([0.0, 1.0] * 50, [1.0, 0.0] * 50)["interval_95"]
    assert interval == pytest.approx((-0.196, 0.196), abs=0.02)


def test_a_share_shows_how_uncertain_it_is() -> None:
    # Calculated by hand with Wilson's formula and z = 1.96.
    half = share(15, 30)
    assert half.interval_95 == pytest.approx((0.332, 0.668), abs=0.0005)
    # 30 of 30 does not mean that the system never makes a mistake.
    assert share(30, 30).interval_95 == pytest.approx((0.886, 1), abs=0.001)
    assert share(0, 30).interval_95 == pytest.approx((0, 0.114), abs=0.001)
