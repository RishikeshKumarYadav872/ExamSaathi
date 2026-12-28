"""Splits pages into chunks that fit the embedding model.

Only the worker imports this file: the splitter library is slow to load.
"""

from functools import lru_cache
from pathlib import Path

from langchain_text_splitters import RecursiveCharacterTextSplitter
from tokenizers import Tokenizer

from app.core.config import get_settings
from app.ingestion.types import Chunk

# From https://huggingface.co/BAAI/bge-small-en-v1.5 (MIT licence), revision
# 5c38ec7c405ec4b44b94cc5a9bb96e735b38267a. It must belong to the embedding model we use.
TOKENIZER_FILE = Path(__file__).with_name("bge-small-en-v1.5.tokenizer.json")

# Try to cut between paragraphs, then sentences, then lines, then words.
_SEPARATORS = [r"\n\n", r"(?<=[.!?।])\s+", r"\n", r" ", ""]


def split_pages(pages: list[str]) -> list[Chunk]:
    """Split each page on its own, so every chunk belongs to exactly one page."""
    settings = get_settings()
    splitter = RecursiveCharacterTextSplitter(
        separators=_SEPARATORS,
        is_separator_regex=True,
        keep_separator="end",
        chunk_size=settings.chunk_tokens,
        chunk_overlap=settings.chunk_overlap_tokens,
        length_function=_length,
    )
    return [
        Chunk(page_number, content, count_tokens(content))
        for page_number, page in enumerate(pages, start=1)
        for content in splitter.split_text(page)
        if any(character.isalnum() for character in content)
    ]


def count_tokens(text: str) -> int:
    """How many pieces the embedding model sees, without its two extra marker tokens."""
    return len(_tokenizer().encode(text, add_special_tokens=False).ids)


def _length(text: str) -> int:
    # The model counts any "word" over 100 letters as a single unknown token. Without the
    # second value, a page of broken text could become one enormous chunk.
    return max(count_tokens(text), len(text) // 10)


@lru_cache
def _tokenizer() -> Tokenizer:
    tokenizer = Tokenizer.from_file(str(TOKENIZER_FILE))
    tokenizer.no_truncation()  # Otherwise long texts could be cut and counted wrongly.
    tokenizer.no_padding()
    return tokenizer
