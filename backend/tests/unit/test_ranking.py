import math
import random
import uuid
from collections import Counter

import pytest
from rank_bm25 import BM25Okapi

from app.repositories.chunks import WordMatch
from app.services.ranking import K1, B, best_first, bm25, fuse

A, C, D, E = (uuid.UUID(int=number) for number in range(1, 5))


def _matches(texts: list[list[str]], question: set[str]) -> list[WordMatch]:
    return [
        WordMatch(uuid.UUID(int=index), len(words), word, count)
        for index, words in enumerate(texts)
        for word, count in Counter(words).items()
        if word in question
    ]


def test_scores_equal_those_of_a_known_library() -> None:
    """The library calculates rarity a little differently: without "1 +", so a word in more than
    half of the texts would count against a text. We give it our rarity and compare the rest."""
    rng = random.Random(8)  # noqa: S311
    vocabulary = [f"w{number}" for number in range(40)]
    texts = [rng.choices(vocabulary, k=rng.randint(3, 60)) for _ in range(200)]
    question = {"w1", "w7", "w39", "missing"}

    reference = BM25Okapi(texts, k1=K1, b=B)
    for word in reference.idf:
        found_in = sum(word in text for text in texts)
        reference.idf[word] = math.log(1 + (200 - found_in + 0.5) / (found_in + 0.5))
    expected = reference.get_scores(sorted(question))

    average = sum(map(len, texts)) / len(texts)
    ours = bm25(_matches(texts, question), total_chunks=200, average_length=average)
    assert sum(score > 0 for score in expected) == len(ours) > 50
    for index, score in enumerate(expected):
        assert ours.get(uuid.UUID(int=index), 0) == pytest.approx(score)


def test_a_rare_word_counts_more() -> None:
    matches = [WordMatch(A, 10, "rare", 1)]
    matches += [WordMatch(uuid.UUID(int=n), 10, "common", 1) for n in range(10, 60)]
    scores = bm25(matches, total_chunks=100, average_length=10)
    assert scores[A] > 5 * scores[uuid.UUID(int=10)] > 0


def test_a_word_in_every_text_never_counts_against_it() -> None:
    matches = [WordMatch(id_, 10, "database", 1) for id_ in (A, C)]
    assert min(bm25(matches, total_chunks=2, average_length=10).values()) > 0


def test_long_texts_are_held_back() -> None:
    matches = [WordMatch(A, 400, "dns", 1), WordMatch(C, 40, "dns", 1)]
    scores = bm25(matches, total_chunks=50, average_length=200)
    assert best_first(scores, 10) == [C, A]


def test_best_first_is_limited_and_breaks_ties_by_id() -> None:
    assert best_first({D: 1.0, C: 1.0, A: 0.5, E: 2.0}, 3) == [E, C, D]


def test_fusion() -> None:
    # C is first and third: 1/61 + 1/63. A is second twice: 2/62. D is in one list only.
    assert fuse([[C, A, D], [E, A, C]], 60) == [C, A, E, D]


def test_the_first_list_decides_ties() -> None:
    assert fuse([[D, C, A], [A, C, D]], 60) == [D, A, C]
    assert fuse([[A, C, D], [D, C, A]], 60) == [A, D, C]


def test_fusion_of_one_or_no_list() -> None:
    assert fuse([[D, A, C]], 60) == [D, A, C]
    assert fuse([[D, A, C], []], 60) == [D, A, C]
    assert fuse([], 60) == []


def test_the_constant_decides_how_much_the_first_place_is_worth() -> None:
    first_once, twice_in_the_middle = [A, D, E, C], [uuid.UUID(int=9), D, E, C]
    assert fuse([first_once, twice_in_the_middle], 1)[0] == D
    ranking_1 = [A, *(uuid.UUID(int=n) for n in range(10, 14)), C]
    ranking_2 = [*(uuid.UUID(int=n) for n in range(20, 25)), C]
    assert fuse([ranking_1, ranking_2], 1)[0] == A
    assert fuse([ranking_1, ranking_2], 60)[0] == C
