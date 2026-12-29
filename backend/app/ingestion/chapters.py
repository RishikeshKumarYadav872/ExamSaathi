"""Finds where the chapters of a document begin.

The bookmarks of a PDF are the best source, but many lecture notes have none. Then we look for
headings such as "Unit 3: Deadlocks". If there are none either, a document has no chapters, and
summaries are divided by pages instead.
"""

import re
from collections.abc import Iterable, Sequence

from app.core.names import is_hidden
from app.ingestion.types import Bookmark, Chapter

# With more than this, the bookmarks are probably one for each slide.
MAX_CHAPTERS = 60
_MAX_TITLE_LENGTH = 200
_HEADING_LINES = 3

_WORDS = "Chapter|Unit|Module|Lecture|Lesson|Part"
# The title must not begin with a small letter: "Chapter 5 we saw" is a normal sentence.
_HEADING = re.compile(
    rf"(?P<label>(?:{_WORDS}|{_WORDS.upper()})\s+(?:\d{{1,3}}|[IVXL]{{1,7}}))"
    r"(?:(?:\s*[:.\-–—]\s*|\s+)(?P<title>[^a-z].{0,120})?)?"
)


def find_chapters(raw_pages: Sequence[str], bookmarks: Sequence[Bookmark]) -> list[Chapter]:
    """The pages must not be cleaned: a chapter name is often a header that repeats."""
    return _from_bookmarks(bookmarks, len(raw_pages)) or _from_headings(raw_pages)


def _from_bookmarks(bookmarks: Sequence[Bookmark], page_count: int) -> list[Chapter]:
    # Often the highest level is only the title of the book.
    for level in range(3):
        chapters = _merge(
            Chapter(title, bookmark.page_number)
            for bookmark in bookmarks
            if bookmark.level == level
            and 1 <= bookmark.page_number <= page_count
            and (title := _clean(bookmark.title))
        )
        if len(chapters) >= 2:
            return chapters if len(chapters) <= MAX_CHAPTERS else []
    return []


def _from_headings(pages: Sequence[str]) -> list[Chapter]:
    chapters = []
    last_label = ""
    for number, page in enumerate(pages, start=1):
        lines = [line for raw in page.splitlines() if (line := _clean(raw))]
        # A page with several of them is a list of contents.
        if sum(_HEADING.fullmatch(line) is not None for line in lines) > 2:
            continue
        for position, line in enumerate(lines[:_HEADING_LINES]):
            heading = _HEADING.fullmatch(line)
            if heading is None:
                continue
            label, title = heading["label"], heading["title"] or ""
            # "Unit 3" can be at the top of every page of this unit.
            if label.lower() != last_label:
                last_label = label.lower()
                # The title is often on the next line.
                following = lines[position + 1] if position + 1 < len(lines) else ""
                if not title and len(following) <= 80 and not following.endswith("."):
                    title = following
                chapters.append(Chapter(f"{label}: {title}" if title else label, number))
            break
    chapters = _merge(chapters)
    return chapters if 2 <= len(chapters) <= MAX_CHAPTERS else []


def _merge(chapters: Iterable[Chapter]) -> list[Chapter]:
    """In the order of the pages. We know only pages, so two on the same page become one."""
    result: list[Chapter] = []
    for chapter in sorted(chapters, key=lambda chapter: chapter.first_page):
        if result and result[-1].first_page == chapter.first_page:
            title = f"{result[-1].title} / {chapter.title}"[:_MAX_TITLE_LENGTH]
            result[-1] = Chapter(title, chapter.first_page)
        else:
            result.append(chapter)
    return result


def _clean(title: str) -> str:
    visible = "".join(" " if is_hidden(character) else character for character in title)
    return " ".join(visible.split())[:_MAX_TITLE_LENGTH]
