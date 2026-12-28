import pytest

from app.ingestion.words import split_words


@pytest.mark.parametrize("name", ["CS-204", "CS204", "cs 204", "(Cs–204)"])
def test_a_code_is_found_however_it_is_written(name: str) -> None:
    assert split_words(name) == ["cs", "204"]


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("TCP/IP", ["tcp", "ip"]),
        ("C, C++ and C#", ["c", "c++", "c#"]),
        ("Section 4.2.", ["section", "4.2"]),
        ("50,000 x²", ["50", "000", "x²"]),
        ("snake_case", ["snak", "cas"]),
        ("Prüfung नमस्ते", ["prüfung", "नमस", "त"]),
        ("", []),
        ("What is it? \x00 🙂 --", []),
    ],
)
def test_words(text: str, words: list[str]) -> None:
    assert split_words(text) == words


@pytest.mark.parametrize(
    ("one", "many"),
    [("query", "queries"), ("index", "indexes"), ("cache", "caches"), ("process", "process")],
)
def test_one_and_many_are_the_same_word(one: str, many: str) -> None:
    assert split_words(one) == split_words(many)


@pytest.mark.parametrize("word", ["analysis", "virus", "class", "gas"])
def test_words_that_only_look_like_plurals(word: str) -> None:
    assert split_words(word) == [word]


def test_repetitions_and_order_are_kept() -> None:
    assert split_words("Lock the lock, then unlock") == ["lock", "lock", "unlock"]


def test_a_very_long_word_is_cut() -> None:
    assert [len(word) for word in split_words("x" * 10_000)] == [50]
