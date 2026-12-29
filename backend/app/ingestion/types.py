from dataclasses import dataclass
from typing import NamedTuple


@dataclass(frozen=True)
class Chunk:
    page_number: int
    content: str
    token_count: int


class Bookmark(NamedTuple):
    level: int  # 0 is the highest.
    title: str
    page_number: int


class Chapter(NamedTuple):
    title: str
    first_page: int  # It ends where the next one begins.
