import time

import pytest

from app.ingestion.clean import clean_pages, has_text


def _clean(page: str) -> str:
    return clean_pages([page])[0]


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("exam\x02ple of a break", "example of a break"),
        ("Entity\x02Relationship model", "Entity-Relationship model"),
        ("COVID\x0219", "COVID-19"),
        ("a well\x02known rule. It is well-known.", "a well-known rule. It is well-known."),
        ("de\ufb01nition of \ufb02ow", "definition of flow"),
        ("E = mc² and H₂O", "E = mc² and H₂O"),  # x2 would be a different formula.
        ("a\tb \u00a0 c", "a b c"),
        ("  one  \r\n\r\n\r\n\r\ntwo", "one\n\ntwo"),
        ("\uf0b7 bullet\u200b\x00", "bullet"),
        ("broken \ud800 letter", "broken letter"),  # PostgreSQL cannot store this character.
        ("e\u0301", "é"),
        ("क्\u200dष", "क्\u200dष"),
    ],
)
def test_text_is_repaired(raw: str, clean: str) -> None:
    assert _clean(raw).replace("  ", " ") == clean


def _page(number: int, *, header: str = "DBMS Notes", footer: str = "Page {} of 6") -> str:
    body = "\n".join(f"Fact {number}.{line} about databases" for line in range(1, 5))
    return f"{header}\n{body}\n{footer.format(number)}"


def test_repeated_headers_and_page_numbers_are_removed() -> None:
    pages = clean_pages([_page(n) for n in range(1, 7)])
    assert len(pages) == 6
    assert pages[0].startswith("DBMS Notes\nFact 1.1")  # Kept once: it may be the topic.
    assert "Page" not in pages[0]
    for number, page in enumerate(pages[1:], start=2):
        assert page.split("\n") == [f"Fact {number}.{n} about databases" for n in range(1, 5)]


@pytest.mark.parametrize("footer", ["{}", "- {} -", "p. {}", "{} / 6", "Slide {}"])
def test_page_numbers_are_removed_even_if_they_start_late(footer: str) -> None:
    pages = clean_pages([_page(n, header=str(n + 10), footer=footer) for n in range(1, 7)])
    assert all(page.startswith("Fact") and page.endswith("databases") for page in pages)


def test_real_content_is_not_removed() -> None:
    different = [f"Topic {chr(64 + n)}\nIts explanation\nYear {1990 + n * n}" for n in range(1, 7)]
    assert clean_pages(different)[0] == different[0]
    assert [page.split("\n")[0] for page in clean_pages(different)] == [
        page.split("\n")[0] for page in different
    ]
    few = [_page(n) for n in range(1, 4)]  # Too few pages to be sure.
    assert clean_pages(few) == few
    on_two_of_six = [_page(n, header="Joins" if n < 3 else f"Part {n * n}") for n in range(1, 7)]
    assert clean_pages(on_two_of_six)[1].startswith("Joins")


@pytest.mark.parametrize("title", ["Question {}", "Unit {}: Joins", "{}. Define a key", "{}NF"])
def test_numbered_content_is_never_taken_for_a_page_number(title: str) -> None:
    pages = [f"{title.format(n)}\nText {n * n}\nMore {n * n + 1}" for n in range(1, 9)]
    assert clean_pages(pages) == pages


def test_repeated_line_inside_a_page_stays() -> None:
    pages = [f"A{n}a\nB{n}b\nSyntax:\nC{n}c\nD{n}d" for n in "vwxyz"]
    assert all("Syntax:" in page for page in clean_pages(pages))


def test_a_scanners_stamp_is_not_content() -> None:
    assert not has_text("Scanned App 12")
    assert not has_text("")
    assert has_text("Normalization reduces redundancy")
    assert has_text("सामान्यीकरण डेटाबेस में दोहराव कम करता है")


@pytest.mark.parametrize("harmful", ["a" * 500_000, "-" * 500_000, "a-" * 250_000, " " * 500_000])
def test_a_giant_word_does_not_block_the_worker(harmful: str) -> None:
    started = time.perf_counter()
    clean_pages([harmful, "1" + "." * 149] * 2)
    assert time.perf_counter() - started < 10  # Without limits: hours.
