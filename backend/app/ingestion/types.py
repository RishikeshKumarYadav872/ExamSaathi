from dataclasses import dataclass


@dataclass(frozen=True)
class Chunk:
    page_number: int
    content: str
    token_count: int
