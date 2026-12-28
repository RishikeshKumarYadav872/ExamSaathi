import time

import pytest

from app.services.quotes import find_quote

PASSAGE = (
    "The final examination takes three hours and counts for 60\npercent of the grade.\n\n"
    "It isn’t “open book” – bring a pen. A late report loses 2.5 percent, or 140 points."
)


@pytest.mark.parametrize(
    ("quote", "expected"),
    [
        ("takes three hours", "takes three hours"),
        ("TAKES  Three\nHours", "takes three hours"),
        ("counts for 60 percent of the grade.", "counts for 60 percent of the grade"),
        ('It isn\'t "open book" - bring a pen.', "It isn’t “open book” – bring a pen"),
        ('"The final examination takes"', "The final examination takes"),
        ("grade. It isn't", "grade. It isn’t"),
    ],
)
def test_real_quotes_come_back_in_our_own_words(quote: str, expected: str) -> None:
    assert find_quote(PASSAGE, quote) == expected


@pytest.mark.parametrize(
    "quote",
    [
        "takes two hours",
        "takes three hours and counts for 6",  # Half a number.
        "5 percent, or 140 points",  # "2.5 percent"
        "40 points. ",
        "report loses 2.5 percent, or 14",
        "examination takes three hour",  # Half a word.
        "The final examination ... of the grade",
        "The final examination counts",  # Real words, but not next to each other.
        "of the",  # Too short to prove anything.
        "",
        " .\"' ",
        "\x00",
    ],
)
def test_everything_else_is_refused(quote: str) -> None:
    assert find_quote(PASSAGE, quote) is None


def test_a_later_whole_match_is_found_after_a_half_one() -> None:
    assert find_quote("loses 12.5 percent today, or 5 percent today", "5 percent today") == (
        "5 percent today"
    )


@pytest.mark.parametrize(
    ("passage", "quote"),
    [
        ("Temperature -5 degrees outside", "5 degrees outside"),
        ("between 2-5 percent in total", "5 percent in total"),
        ("it costs about 3.5 rupees", "it costs about 3"),
        ("it costs about 3-4 rupees", "it costs about 3"),
    ],
)
def test_a_number_is_never_cut(passage: str, quote: str) -> None:
    assert find_quote(passage, quote) is None


def test_other_scripts_and_letters_that_grow() -> None:
    assert find_quote("गतिरोध में प्रक्रियाएँ रुक जाती हैं।", "प्रक्रियाएँ रुक जाती हैं") == "प्रक्रियाएँ रुक जाती हैं"
    # Lower case makes "ß" two letters, so positions must not move.
    assert find_quote("Die Straße ist sehr lang heute.", "STRASSE IST SEHR lang") == (
        "Straße ist sehr lang"
    )
    # The same letter, stored as one character and as two.
    assert find_quote("Café closes at nine", "cafe\u0301 closes at") == "Café closes at"


def test_a_harmful_passage_does_not_keep_us_busy() -> None:
    started = time.monotonic()
    assert find_quote("a" * 5000, "a" * 2500) is None
    assert time.monotonic() - started < 2
