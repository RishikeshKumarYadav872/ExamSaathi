"""Finds the other half of a sentence that continues on the next page.

Passages never cross a page, so that every quote has exactly one page number. The price: a
sentence at the end of a page is cut in two, and the search may find only one half. Then we add
the passage with the other half. Both keep their own page, so every citation stays exact.
"""

import re
from collections.abc import Iterator, Mapping, Sequence
from uuid import UUID

from app.repositories.chunks import PagePassage, SearchHit

# A document and the position of a passage in it.
type Position = tuple[UUID, int]

_SENTENCE_END = re.compile(r"[.!?:;।][\"'”’)\]]*$")


def neighbours(hits: Sequence[SearchHit]) -> set[Position]:
    """The passages directly before and after, without those that were found anyway."""
    around = {(hit.document_id, hit.chunk_index + step) for hit in hits for step in (-1, 1)}
    return around - {(hit.document_id, hit.chunk_index) for hit in hits}


def add_other_halves(
    hits: Sequence[SearchHit], around: Mapping[Position, PagePassage]
) -> list[SearchHit | PagePassage]:
    """Keep the order of the search, and put every other half next to the one that was found."""
    result = list[SearchHit | PagePassage]()
    for passage in _in_reading_order(hits, around):
        if passage not in result:  # The same half can belong to two passages.
            result.append(passage)
    return result


def _in_reading_order(
    hits: Sequence[SearchHit], around: Mapping[Position, PagePassage]
) -> Iterator[SearchHit | PagePassage]:
    for hit in hits:
        before = around.get((hit.document_id, hit.chunk_index - 1))
        after = around.get((hit.document_id, hit.chunk_index + 1))
        if before and _is_cut_between(before, hit):
            yield before
        yield hit
        if after and _is_cut_between(hit, after):
            yield after


def _is_cut_between(left: SearchHit | PagePassage, right: SearchHit | PagePassage) -> bool:
    return right.page_number == left.page_number + 1 and continues(left.content, right.content)


def continues(end_of_page: str, next_page: str) -> bool:
    """Careful on purpose: a heading also has no full stop, but then a capital letter follows.

    So we miss a sentence whose second half starts with a name or a number.
    """
    start = next_page.lstrip(" \n\"'“‘([")
    return start[:1].islower() and not _SENTENCE_END.search(end_of_page.rstrip())
