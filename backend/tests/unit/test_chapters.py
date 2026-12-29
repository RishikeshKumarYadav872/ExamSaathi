import time

import pytest

from app.ingestion.chapters import MAX_CHAPTERS, find_chapters
from app.ingestion.types import Bookmark

FIVE = [f"Text of page {n}" for n in range(1, 6)]


def test_bookmarks_become_chapters_in_page_order() -> None:
    marks = [Bookmark(0, "Trees", 4), Bookmark(0, " Lists\u200b \n and stacks ", 1)]
    assert find_chapters(FIVE, marks) == [("Lists and stacks", 1), ("Trees", 4)]


def test_the_title_of_the_book_is_not_a_chapter() -> None:
    marks = [Bookmark(0, "My book", 1), Bookmark(1, "One", 1), Bookmark(1, "Two", 3)]
    assert find_chapters(FIVE, marks) == [("One", 1), ("Two", 3)]


def test_two_chapters_on_one_page_become_one() -> None:
    marks = [Bookmark(0, "One", 2), Bookmark(0, "Two", 2), Bookmark(0, "Three", 3)]
    assert find_chapters(FIVE, marks) == [("One / Two", 2), ("Three", 3)]


def test_useless_bookmarks_are_ignored() -> None:
    marks = [Bookmark(0, "Too far", 9), Bookmark(0, "\u200b", 2), Bookmark(0, "Only one", 3)]
    assert find_chapters(FIVE, marks) == []
    slides = [f"Slide {n}" for n in range(MAX_CHAPTERS + 1)]
    marks = [Bookmark(0, slide, n) for n, slide in enumerate(slides, start=1)]
    assert find_chapters(slides, marks) == []


def test_headings_are_used_if_there_are_no_bookmarks() -> None:
    pages = [
        "Contents\nUnit 1: Processes\nUnit 2: Memory\nUnit 3: Files",
        "Operating Systems\r\nUNIT 1\r\nProcesses and threads\r\nA process is a running program.",
        "UNIT 1\nmore about processes",
        "Unit 2 - Memory\nVirtual memory uses the disk.",
        "Chapter IV\nThis one has only a sentence after it.",
        "Chapter V\n" + "a long line of normal text without a full stop " * 3,
    ]
    assert find_chapters(pages, []) == [
        ("UNIT 1: Processes and threads", 2),
        ("Unit 2: Memory", 4),
        ("Chapter IV", 5),
        ("Chapter V", 6),
    ]


@pytest.mark.parametrize(
    "line",
    [
        "Chapter 5 we already saw that this is wrong",
        "In Chapter 5 this was explained",
        "Part of the answer",
        "unit 7",
        "Units 1 Overview",
        "Module 1234",
    ],
)
def test_normal_sentences_are_not_headings(line: str) -> None:
    assert find_chapters(["Unit 1: Real", line, "Text"], []) == []


def test_headings_only_count_at_the_top_of_a_page() -> None:
    page = "One\nTwo\nThree\nUnit 2: Too low"
    assert find_chapters(["Unit 1: Real", page], []) == []


def test_a_harmful_page_does_not_keep_us_busy() -> None:
    start = time.perf_counter()
    find_chapters(["Unit 1 " + " " * 100_000 + "\n" + "Unit " * 50_000] * 3, [])
    assert time.perf_counter() - start < 2
