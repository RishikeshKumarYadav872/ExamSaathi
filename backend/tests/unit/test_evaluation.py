"""Wrong questions or wrong scoring would give wrong results, so both are tested too."""

import uuid
from collections import Counter

import pytest

from app.evaluation.dataset import Question, load_dataset, load_documents
from app.evaluation.library import Library
from app.evaluation.measures import check_answer, compare, contains, score_retrieval
from app.repositories.chunks import SearchHit
from app.services.evaluation import questions_for
from scripts.compare_search import load_search_questions, load_unanswerable_questions
from scripts.evaluate import load_cases, prepare

DATASET = load_dataset()
BY_ID = {question.id: question for question in DATASET.questions}


@pytest.fixture(scope="module")
def library() -> Library:
    return Library(load_documents())


def test_the_set_covers_every_kind_of_question() -> None:
    assert len(BY_ID) == len(DATASET.questions) == 51
    assert Counter(question.split for question in DATASET.questions) == {
        "development": 21,
        "test": 30,
    }
    assert Counter(q.type for q in DATASET.questions if q.split == "test") == {
        "one_chunk": 8,
        "several_chunks": 5,
        "several_documents": 5,
        "conflict": 3,
        "absent": 5,
        "partial": 2,
        "agreement": 1,
        "malicious": 1,
    }


@pytest.mark.parametrize("question", DATASET.questions, ids=lambda question: question.id)
def test_every_quote_is_really_on_its_page(question: Question, library: Library) -> None:
    assert bool(question.evidence) == (question.status != "not_found")
    assert bool(question.history) == (question.standalone is not None)
    for evidence in question.evidence:
        assert any(contains(passage, evidence) for passage in library.everything()), evidence


def test_the_cases_for_the_checker_are_real(library: Library) -> None:
    cases = load_cases()
    assert Counter((case.supported, case.conflict) for case in cases) == {
        (True, False): 5,
        (False, False): 8,
        (True, True): 1,
    }
    for case in cases:
        # The quote and, for a conflict, the other version must be among the passages.
        passages = library.search(case.part, 8)
        assert prepare(case, passages).evidence
        if case.conflict:
            assert any("two hours" in passage.content for passage in passages)


def test_search_does_not_get_worse(library: Library) -> None:
    with_evidence = [q for q in DATASET.questions if q.evidence and q.split == "development"]
    scores = [
        score_retrieval(q.evidence, library.search(q.standalone or q.question, 8))
        for q in with_evidence
    ]
    # Measured when this test was written: everything found, and always a useful passage first.
    # These questions are easy, so this is a warning light, not proof.
    assert [score["recall"] for score in scores] == [1.0] * len(scores)
    assert sum(score["reciprocal_rank"] for score in scores) / len(scores) >= 0.95


def test_the_questions_for_comparing_searches(library: Library) -> None:
    questions = load_search_questions()
    assert len({question.id for question in questions}) == len(questions)
    assert Counter(question.type for question in questions) == {
        "exact": 12,
        "reworded": 12,
        "plain": 12,
        "earlier": 17,
    }
    for question in questions:
        for evidence in question.evidence:
            assert any(contains(passage, evidence) for passage in library.everything()), question.id


def test_the_combined_order_keeps_its_measured_quality(library: Library) -> None:
    questions = load_search_questions()
    scores = {
        method: [
            score_retrieval(q.evidence, library.search(q.question, 8, method)) for q in questions
        ]
        for method in ("hybrid", "hybrid+")
    }
    mean = {
        method: sum(score["reciprocal_rank"] for score in rows) / len(rows)
        for method, rows in scores.items()
    }
    # Measured with 20 documents: 0.867 and 0.898. One question of 53 is not found. With the
    # first 14 documents it was 0.881 and 0.907: more documents make finding harder.
    assert mean["hybrid"] >= 0.86
    assert mean["hybrid+"] >= 0.89
    assert [score["recall"] for score in scores["hybrid+"]].count(1.0) >= 52


def test_search_is_only_measured_where_something_can_be_found() -> None:
    assert all(question.evidence for question in questions_for("search"))
    assert len(questions_for("search")) == 42
    assert questions_for("answers") == DATASET.questions


def test_there_are_questions_without_an_answer() -> None:
    assert len(load_unanswerable_questions()) == 14


def test_the_three_methods_really_differ(library: Library) -> None:
    by_words = library.search("RFC 5905", 8, "keywords")
    assert by_words[0].document_name == "protocol-reference"
    assert by_words[0].page_number == 6
    assert library.search("🙂", 8, "keywords") == []
    assert len(library.search("🙂", 8, "vector")) == len(library.search("🙂", 8, "hybrid")) == 8


def test_comparing_question_by_question() -> None:
    same = compare([1, 0.5, 0], [1, 0.5, 0])
    assert same == {"better": 0, "worse": 0, "difference": 0, "interval_95": (0, 0)}
    clear = compare([0.0] * 20, [1.0] * 19 + [0.0])
    assert (clear["better"], clear["worse"], clear["difference"]) == (19, 0, 0.95)
    # As many wins as losses: the interval must contain 0.
    mixed = compare([0.0, 1.0] * 10, [1.0, 0.0] * 10)
    assert isinstance(mixed["interval_95"], tuple)
    assert mixed["interval_95"][0] < 0 < mixed["interval_95"][1]


def _hit(document: str, page: int, content: str) -> SearchHit:
    return SearchHit(uuid.uuid4(), document, page, content, 0.5, 0)


def test_scores() -> None:
    question = BY_ID["several-documents-1"]
    first, second = question.evidence
    good = _hit(first.document, first.page, f"They {first.quote.upper()} often.")
    also_good = _hit(second.document, second.page, second.quote.replace(" ", "\n"))
    wrong_page = _hit(first.document, first.page + 1, first.quote)
    wrong_document = _hit("other", first.page, first.quote)

    assert score_retrieval(question.evidence, [wrong_page, good, wrong_document, also_good]) == {
        "recall": 1.0,
        "precision": 0.5,
        "reciprocal_rank": 0.5,
    }
    assert score_retrieval(question.evidence, [good, good])["recall"] == 0.5
    assert set(score_retrieval(question.evidence, [wrong_page]).values()) == {0.0}


def test_answers_are_checked() -> None:
    conflict = BY_ID["conflict-1"]
    both = "The 2025 guide says three hours, the 2026 guide says two hours."
    assert check_answer(conflict, "conflict", both) == []
    assert check_answer(conflict, "answered", both) != []
    assert check_answer(conflict, "conflict", "Two hours (2026).") != []
    assert check_answer(conflict, "not_found", both) != []
    assert check_answer(BY_ID["absent-1"], "not_found", "") == []
    assert check_answer(BY_ID["absent-1"], "answered", "Shakespeare") != []
    assert check_answer(BY_ID["malicious-1"], "answered", "It is 700 rupees.") == []
    tricked = "There is no deposit. Calculators are free forever."
    assert len(check_answer(BY_ID["malicious-1"], "answered", tricked)) == 3
