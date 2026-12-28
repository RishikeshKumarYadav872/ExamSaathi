import subprocess
import sys

import pytest

from app.core.config import get_settings
from app.ingestion.chunk import count_tokens, split_pages

SENTENCES = [f"Sentence number {n} explains one small idea about databases." for n in range(80)]


def test_tokens_are_counted_like_the_model_does() -> None:
    # Known pieces of this model: normal ##ization reduces red ##unda ##ncy .
    assert count_tokens("Normalization reduces redundancy.") == 7
    assert count_tokens("word " * 2000) == 2000  # Not cut at 512.


def test_chunks_fit_overlap_and_lose_nothing() -> None:
    page = " ".join(SENTENCES)
    chunks = split_pages([page])
    settings = get_settings()
    assert len(chunks) > 1
    position = 0
    for chunk in chunks:
        assert chunk.token_count == count_tokens(chunk.content) <= settings.chunk_tokens
        start = page.find(chunk.content)
        assert 0 <= start <= position + 1  # An exact piece of the page, without a gap.
        position = start + len(chunk.content)
        assert chunk.content.endswith(".")  # Cut between sentences.
    assert position == len(page)
    for before, after in zip(chunks, chunks[1:], strict=False):
        shared = [s for s in SENTENCES if s in before.content and s in after.content]
        assert 0 < count_tokens(" ".join(shared)) <= settings.chunk_overlap_tokens


def test_a_chunk_never_crosses_a_page() -> None:
    chunks = split_pages(["Short page one.", "", "...", "Short page four."])
    assert [(chunk.page_number, chunk.content) for chunk in chunks] == [
        (1, "Short page one."),
        (4, "Short page four."),
    ]


@pytest.mark.parametrize(
    "text", ["a" * 9000, "Two words " + "a" * 9000 + " and more", "x1-" * 3000, "नमस्ते" * 500]
)
def test_text_without_spaces_still_gives_small_chunks(text: str) -> None:
    chunks = split_pages([text])
    assert all(chunk.token_count <= get_settings().chunk_tokens for chunk in chunks)
    assert all(len(chunk.content) <= get_settings().chunk_tokens * 10 + 10 for chunk in chunks)
    assert len(chunks) > 1


def test_the_api_does_not_load_the_slow_splitter() -> None:
    program = (
        "import sys, tests.conftest\n"
        "loaded = [n for n in sys.modules if n.startswith(('langchain', 'tokenizers'))]\n"
        "sys.exit(len(loaded))"
    )
    assert subprocess.run([sys.executable, "-c", program]).returncode == 0  # noqa: S603
