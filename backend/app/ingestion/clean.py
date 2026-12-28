"""Repairs text that was extracted from a PDF, without changing what it says.

A PDF stores letters at positions, not sentences. So the raw text has broken words, odd
characters, and the same header on every page.
"""

import re
import unicodedata
from collections import Counter

from app.core.names import is_hidden

# One combined character that stands for several letters. Without this, a search for
# "definition" would not find "deﬁnition". We do not use full NFKC normalisation: it would
# also turn "x²" into "x2", and that changes the meaning of a formula.
_LIGATURES = str.maketrans(
    {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"}
)
# The PDF engine marks a hyphen at the end of a line with this invisible character.
# Lengths are limited to 50: without a limit, one "word" of a million letters in a harmful
# PDF would keep these patterns busy for hours.
_LINE_END_HYPHEN = re.compile(r"(\w{0,50})\x02(?=(\w{0,50}))")
_HYPHENATED_WORD = re.compile(r"\b\w{1,50}-\w{1,50}\b")

# "7", "- 7 -", "Page 7", "7 / 20", "Page 7 of 20"
_PAGE_NUMBER = re.compile(r"\W*(?:page|pg|p|slide)?\W*(\d+)\W*(?:of\W*)?(?:\d+)?\W*", re.IGNORECASE)

# A line repeated at the top or bottom of more than half of the pages is a header or footer.
_MIN_PAGES_FOR_HEADERS = 4
_EDGE_LINES = 2
_MAX_HEADER_LENGTH = 150


def clean_pages(pages: list[str]) -> list[str]:
    """Clean every page. The list keeps its length, so page numbers stay correct."""
    hyphenated_words = {word.lower() for page in pages for word in _HYPHENATED_WORD.findall(page)}
    return _remove_running_lines([_clean_page(page, hyphenated_words) for page in pages])


def has_text(page: str) -> bool:
    """A page number or a scanner's stamp alone is not content."""
    return sum(character.isalnum() for character in page) >= 20


def _clean_page(page: str, hyphenated_words: set[str]) -> str:
    def join(match: re.Match[str]) -> str:
        """ "exam-" + "ple" is one word, but "well-" + "known" keeps its hyphen."""
        left, right = match[1], match[2]
        is_real_hyphen = (
            f"{left}-{right}".lower() in hyphenated_words  # Written like this elsewhere.
            or not left[-1:].islower()
            or not right[:1].islower()  # "Entity-Relationship"
        )
        return f"{left}-" if is_real_hyphen else left

    page = page.replace("\r\n", "\n").replace("\r", "\n")
    page = _LINE_END_HYPHEN.sub(join, page).translate(_LIGATURES)
    page = unicodedata.normalize("NFC", page)
    page = re.sub(r"[^\S\n]+", " ", page)  # Tabs and unusual spaces become one space.
    page = "".join(character for character in page if character == "\n" or not is_hidden(character))
    page = "\n".join(line.strip() for line in page.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", page).strip()


def _remove_running_lines(pages: list[str]) -> list[str]:
    """Remove page numbers, and headers and footers that repeat.

    A repeated header stays on the first page that has it: for slides it is often the topic.
    When unsure we keep a line. Some clutter is better than losing a student's notes.
    """
    if len(pages) < _MIN_PAGES_FOR_HEADERS:
        return pages

    page_lines = [page.split("\n") for page in pages]
    counts: Counter[str | int] = Counter()
    for number, lines in enumerate(page_lines, start=1):
        # A set: each page votes once, even if a line is both at its top and bottom.
        counts.update({_key(lines[i], number) for i in _edges(lines)})
    running = {key for key, count in counts.items() if count > len(pages) / 2}

    seen: set[str | int] = set()
    result = []
    for number, lines in enumerate(page_lines, start=1):
        remove = set()
        for i in _edges(lines):
            key = _key(lines[i], number)
            if key in running:
                if isinstance(key, int) or key in seen:
                    remove.add(i)
                seen.add(key)
        kept = [line for i, line in enumerate(lines) if i not in remove]
        result.append("\n".join(kept).strip())
    return result


def _edges(lines: list[str]) -> set[int]:
    """Positions of the first and last lines that are not empty."""
    filled = [i for i, line in enumerate(lines) if line]
    edges = filled[:_EDGE_LINES] + filled[-_EDGE_LINES:]
    return {i for i in edges if len(lines[i]) <= _MAX_HEADER_LENGTH}


def _key(line: str, page_number: int) -> str | int:
    """What stays the same on every page: the text, or for a page number its distance.

    "Page 7 of 20" on the 9th page and "Page 8 of 20" on the 10th are both 2 behind. Lines
    with other words, such as "Question 7", are never treated as page numbers.
    """
    match = _PAGE_NUMBER.fullmatch(line)
    return int(match[1]) - page_number if match else line.lower()
