"""The search service for the web.

The rest of the app only knows `WebSearchProvider`, so we can change the service, and tests
never search the real web. A provider receives one question and nothing else.
"""

import time
from functools import lru_cache
from typing import NamedTuple, Protocol

import httpx2
import structlog
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings

logger = structlog.get_logger()

# A failed connection or a server error gets one more chance. "Too many requests" and "no
# credits left" do not: asking again at once would only make it worse.
ATTEMPTS = 2
MAX_REPLY_BYTES = 1_000_000


class WebPage(NamedTuple):
    """Written by strangers. Nothing in it is checked or cleaned yet."""

    url: str
    title: str
    pieces: list[str]  # Separate parts of the page. Between them, text is missing.


class WebSearchUnavailable(Exception):
    """The search did not work. This says nothing about what is on the web."""


class WebSearchProvider(Protocol):
    def search(self, query: str) -> list[WebPage]:
        """Best results first. Raises WebSearchUnavailable if the search did not work."""


class _Result(BaseModel):
    url: str
    title: str = ""
    content: str = ""


class _Reply(BaseModel):
    results: list[_Result]


class TavilySearch:
    def __init__(
        self,
        api_key: str,
        *,
        timeout_seconds: float,
        max_results: int,
        base_url: str = "https://api.tavily.com",
        retry_delay_seconds: float = 1,
    ) -> None:
        self._max_results = max_results
        self._timeout_seconds = timeout_seconds
        self._retry_delay_seconds = retry_delay_seconds
        # Redirects stay off, so the key and the question only ever go to this one address.
        self._client = httpx2.Client(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout_seconds,
        )

    def search(self, query: str) -> list[WebPage]:
        started = time.monotonic()
        for attempt in range(1, ATTEMPTS + 1):
            status: int | None = None
            error: str | None = None
            try:
                status, body = self._post(query)
                if status == 200:
                    pages = _read(body)
                    duration = round((time.monotonic() - started) * 1000)
                    logger.info("web_searched", results=len(pages), duration_ms=duration)
                    return pages
            except (httpx2.HTTPError, ValidationError, _ReplyTooLarge) as exc:
                error = type(exc).__name__
            # Never log the error text: it can repeat the question.
            logger.warning("web_search_failed", status_code=status, error_type=error)
            is_temporary = error == "ConnectError" or (status is not None and status >= 500)
            if not is_temporary or attempt == ATTEMPTS:
                break
            time.sleep(self._retry_delay_seconds)
        raise WebSearchUnavailable

    def _post(self, query: str) -> tuple[int, bytes]:
        request = {
            "query": query,
            "search_depth": "basic",  # One credit. "advanced" costs two.
            "max_results": self._max_results,
            "safe_search": True,
            # We need the words of the pages, not an answer that another model wrote.
            "include_answer": False,
        }
        deadline = time.monotonic() + self._timeout_seconds
        body = bytearray()
        with self._client.stream("POST", "/search", json=request) as response:
            if response.status_code != 200:
                return response.status_code, b""
            for part in response.iter_bytes():
                body += part
                if len(body) > MAX_REPLY_BYTES:
                    raise _ReplyTooLarge
                # The normal timeout starts again with every piece that arrives.
                if time.monotonic() > deadline:
                    raise httpx2.ReadTimeout("too slow")
        return 200, bytes(body)


class _ReplyTooLarge(Exception):
    pass


def _read(body: bytes) -> list[WebPage]:
    return [
        # Tavily puts "[...]" where it left something out. A quote must not cross that gap.
        WebPage(result.url, result.title, result.content.split("[...]"))
        for result in _Reply.model_validate_json(body).results
    ]


@lru_cache
def _tavily() -> TavilySearch:
    settings = get_settings()
    return TavilySearch(
        settings.tavily_api_key.get_secret_value(),
        timeout_seconds=settings.web_search_timeout_seconds,
        max_results=settings.web_search_results,
        base_url=settings.tavily_base_url,
    )


def get_web_search() -> WebSearchProvider | None:
    """None without a key. Then only the Document Only mode works."""
    return _tavily() if get_settings().tavily_api_key.get_secret_value() else None
