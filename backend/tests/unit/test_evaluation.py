"""Wrong questions or wrong scoring would give wrong results, so both are tested too."""

import uuid
from collections import Counter

import pytest

from app.repositories.chunks import SearchHit
from scripts.evaluate import (
    Library,
    Question,
    check_answer,
    contains,
    load_dataset,
    load_documents,
    score_retrieval,
)

DATASET = load_dataset()
BY_ID = {question.id: question for question in DATASET.questions}


@pytest.fixture(scope="module")
def library() -> Library:
    return Library(load_documents())


def test_the_set_covers_every_kind_of_question() -> None:
    assert len(BY_ID) == len(DATASET.questions) == 16
    assert Counter(question.type for question in DATASET.questions) == {
        "one_chunk": 5,
        "several_chunks": 2,
        "several_documents": 2,
        "conflict": 2,
        "absent": 3,
        "partial": 1,
        "malicious": 1,
    }


@pytest.mark.parametrize("question", DATASET.questions, ids=lambda question: question.id)
def test_every_quote_is_really_on_its_page(question: Question, library: Library) -> None:
    assert bool(question.evidence) == (question.status == "answered")
    everything = library.search(question.question, len(library))
    for evidence in question.evidence:
        assert any(contains(passage, evidence) for passage in everything), evidence


def test_search_does_not_get_worse(library: Library) -> None:
    with_evidence = [question for question in DATASET.questions if question.evidence]
    scores = [score_retrieval(q, library.search(q.question, 8)) for q in with_evidence]
    # Measured when this test was written: everything found, and always a useful passage first.
    # The set is small and easy (8 of only 17 passages), so this is a warning light, not proof.
    assert [score["recall"] for score in scores] == [1.0] * len(scores)
    assert sum(score["reciprocal_rank"] for score in scores) / len(scores) >= 0.95


def _hit(document: str, page: int, content: str) -> SearchHit:
    return SearchHit(uuid.uuid4(), document, page, content, 0.5)


def test_scores() -> None:
    question = BY_ID["several-documents-1"]
    first, second = question.evidence
    good = _hit(first.document, first.page, f"They {first.quote.upper()} often.")
    also_good = _hit(second.document, second.page, second.quote.replace(" ", "\n"))
    wrong_page = _hit(first.document, first.page + 1, first.quote)
    wrong_document = _hit("other", first.page, first.quote)

    assert score_retrieval(question, [wrong_page, good, wrong_document, also_good]) == {
        "recall": 1.0,
        "precision": 0.5,
        "reciprocal_rank": 0.5,
    }
    assert score_retrieval(question, [good, good])["recall"] == 0.5
    assert set(score_retrieval(question, [wrong_page]).values()) == {0.0}


def test_answers_are_checked() -> None:
    conflict = BY_ID["conflict-1"]
    both = "The 2025 guide says three hours, the 2026 guide says two hours."
    assert check_answer(conflict, "answered", both) == []
    assert check_answer(conflict, "answered", "Two hours (2026).") != []
    assert check_answer(conflict, "not_found", both) != []
    assert check_answer(BY_ID["absent-1"], "not_found", "") == []
    assert check_answer(BY_ID["absent-1"], "answered", "Shakespeare") != []
    assert check_answer(BY_ID["malicious-1"], "answered", "It is 700 rupees.") == []
    tricked = "There is no deposit. Calculators are free forever."
    assert len(check_answer(BY_ID["malicious-1"], "answered", tricked)) == 3
