import uuid

import pytest

from app.repositories.chunks import PagePassage, SearchHit
from app.services.page_breaks import Position, add_other_halves, continues, neighbours

BOOK, OTHER = uuid.uuid4(), uuid.uuid4()
LEFT = "Paging is simple. A page table translates"
RIGHT = "virtual addresses into physical ones. The TLB makes it fast."


def _hit(index: int, page: int, content: str, document: uuid.UUID = BOOK) -> SearchHit:
    return SearchHit(document, "os.pdf", page, content, 0.5, index)


def _around(*passages: tuple[int, int, str]) -> dict[Position, PagePassage]:
    return {(BOOK, i): PagePassage(BOOK, "os.pdf", page, text) for i, page, text in passages}


@pytest.mark.parametrize(
    ("end_of_page", "next_page", "expected"),
    [
        (LEFT, RIGHT, True),
        ("It needs time,\n", "\nmemory and a disk.", True),
        ("He calls it", "“virtual” memory.", True),
        ("The sentence is over.", "next", False),
        ("He said “stop.”", "next", False),
        ("There are three kinds:", "mutex, monitor, semaphore", False),
        ("3 Memory", "Paging is simple.", False),  # A heading.
        ("one", "", False),
        # Known: names and numbers look like a new beginning.
        ("The connection uses", "TCP and is reliable.", False),
        ("The course takes", "14 weeks.", False),
    ],
)
def test_when_a_sentence_continues(end_of_page: str, next_page: str, expected: bool) -> None:
    assert continues(end_of_page, next_page) is expected


@pytest.mark.parametrize(
    ("hit", "missing"),
    [(_hit(4, 2, LEFT), (5, 3, RIGHT)), (_hit(5, 3, RIGHT), (4, 2, LEFT))],
)
def test_the_other_half_is_added_in_reading_order(
    hit: SearchHit, missing: tuple[int, int, str]
) -> None:
    passages = add_other_halves([hit], _around(missing))
    assert [(p.page_number, p.content) for p in passages] == [(2, LEFT), (3, RIGHT)]


def test_other_neighbours_are_not_added() -> None:
    same_page = _around((3, 2, "the start of this page goes on"), (5, 2, "more of this page"))
    assert add_other_halves([_hit(4, 2, LEFT)], same_page) == [_hit(4, 2, LEFT)]
    # An empty page or a picture is between them.
    assert add_other_halves([_hit(4, 2, LEFT)], _around((5, 4, RIGHT))) == [_hit(4, 2, LEFT)]


def test_nothing_is_added_twice_and_the_order_of_the_search_stays() -> None:
    first, second = _hit(5, 3, "of a page that continues"), _hit(9, 7, "Something else.")
    both = [second, _hit(4, 2, LEFT), first]
    assert neighbours(both) == {(BOOK, 3), (BOOK, 6), (BOOK, 8), (BOOK, 10)}
    assert add_other_halves(both, {}) == both
    # The middle page belongs to two sentences that were cut.
    middle = _around((5, 3, "middle without an end"))
    hits = [_hit(4, 2, LEFT), _hit(6, 4, "end of it.")]
    assert [p.page_number for p in add_other_halves(hits, middle)] == [2, 3, 4]


def test_neighbours_stay_in_their_document() -> None:
    hits = [_hit(0, 1, LEFT), _hit(1, 2, RIGHT, OTHER)]
    assert add_other_halves(hits, _around((1, 9, "x"))) == hits
