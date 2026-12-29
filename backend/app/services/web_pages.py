"""Turns search results into passages that are safe to use. Everything here is untrusted."""

from collections.abc import Sequence
from urllib.parse import urlsplit

from app.core.names import has_hidden_characters, is_hidden
from app.ingestion.clean import clean_pages, has_text
from app.providers.web_search import WebPage
from app.services.sources import WebPassage

MAX_URL_LENGTH = 2000
MAX_TITLE_LENGTH = 200
# The search service sends pieces of about 500 characters. Limits, in case it ever does not.
MAX_PIECE_LENGTH = 3000
MAX_PASSAGES = 20


def to_passages(pages: Sequence[WebPage]) -> list[WebPassage]:
    passages = []
    for page in pages:
        site = read_site(page.url)
        if site is None:
            continue
        for piece in page.pieces:
            [text] = clean_pages([piece[:MAX_PIECE_LENGTH]])
            if has_text(text):
                passages.append(WebPassage(page.url, _clean_title(page.title) or site, site, text))
    return passages[:MAX_PASSAGES]


def read_site(url: str) -> str | None:
    """The website of a normal web address, or None if we should not show it as a link.

    "javascript:..." would run code in the student's browser. "https://bank.com@evil.com"
    leads to evil.com.
    """
    if len(url) > MAX_URL_LENGTH or "\\" in url or has_hidden_characters(url):
        return None
    if any(character.isspace() for character in url):
        return None
    try:
        parts = urlsplit(url)
        # Letters of other alphabets can look like Latin ones. This form shows the difference.
        site = (parts.hostname or "").encode("idna").decode()
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or "@" in parts.netloc:
        return None
    # Only names such as "example.com". "localhost" and "192.168.0.1" are inside someone's network.
    if "." not in site or not site.rsplit(".", 1)[-1][:1].isalpha():
        return None
    return site.removeprefix("www.")


def _clean_title(title: str) -> str:
    visible = "".join(" " if is_hidden(character) else character for character in title)
    return " ".join(visible.split())[:MAX_TITLE_LENGTH].strip()
