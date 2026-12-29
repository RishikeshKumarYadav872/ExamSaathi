"""Our Tavily client against a fake server, and what we accept from web pages."""

import time
from collections.abc import Iterator

import pytest

from app.core.config import get_settings
from app.providers import web_search
from app.providers.web_search import TavilySearch, WebPage, WebSearchUnavailable
from app.services.web_pages import MAX_PASSAGES, read_site, to_passages
from tests.fake_tavily import FakeTavily, results

QUESTION = "When did my private revolution begin?"


@pytest.fixture
def tavily() -> Iterator[FakeTavily]:
    fake = FakeTavily()
    server = fake.start()
    yield fake
    server.shutdown()
    server.server_close()


def _client(tavily: FakeTavily, timeout_seconds: float = 10) -> TavilySearch:
    return TavilySearch(
        "test-key",
        timeout_seconds=timeout_seconds,
        max_results=5,
        base_url=tavily.url,
        retry_delay_seconds=0.01,
    )


def test_what_we_send_and_get_back(tavily: FakeTavily) -> None:
    tavily.respond = lambda _: results(("https://a.example/x", "A", "First. [...] Second."))
    assert _client(tavily).search(QUESTION) == [
        WebPage("https://a.example/x", "A", ["First. ", " Second."])
    ]
    assert (tavily.paths, tavily.keys) == (["/search"], ["Bearer test-key"])
    # The question, and nothing about the student or the documents.
    assert tavily.requests == [
        {
            "query": QUESTION,
            "search_depth": "basic",
            "max_results": 5,
            "safe_search": True,
            "include_answer": False,
        }
    ]


def test_no_results_is_not_an_error(tavily: FakeTavily) -> None:
    tavily.respond = lambda _: results()
    assert _client(tavily).search(QUESTION) == []


@pytest.mark.parametrize(
    ("status_code", "requests"),
    # 432 and 433 mean that the credits are used up. A redirect could lead to a stranger.
    [(500, 2), (503, 2), (429, 1), (400, 1), (401, 1), (432, 1), (433, 1), (307, 1)],
)
def test_errors(tavily: FakeTavily, status_code: int, requests: int) -> None:
    tavily.status_code = status_code
    tavily.headers = {"Location": f"{tavily.url}/elsewhere"}
    with pytest.raises(WebSearchUnavailable):
        _client(tavily).search(QUESTION)
    assert len(tavily.requests) == requests


def test_one_failure_is_repaired(tavily: FakeTavily) -> None:
    tavily.failures = 1
    assert len(_client(tavily).search(QUESTION)) == 1
    assert len(tavily.requests) == 2


@pytest.mark.parametrize(
    "reply", [b"<html>Not JSON</html>", {}, {"results": None}, {"results": [{"title": "x"}]}]
)
def test_a_strange_reply_is_an_error(tavily: FakeTavily, reply: object) -> None:
    tavily.respond = lambda _: reply
    with pytest.raises(WebSearchUnavailable):
        _client(tavily).search(QUESTION)


def test_a_huge_reply_is_refused(tavily: FakeTavily) -> None:
    tavily.respond = lambda _: results(("https://a.example", "A", "x" * 1_100_000))
    with pytest.raises(WebSearchUnavailable):
        _client(tavily).search(QUESTION)


def test_a_slow_service_does_not_block_us_forever(tavily: FakeTavily) -> None:
    tavily.delay_seconds = 2
    started = time.monotonic()
    with pytest.raises(WebSearchUnavailable):
        _client(tavily, timeout_seconds=0.2).search(QUESTION)
    assert time.monotonic() - started < 1.5
    assert len(tavily.requests) == 1  # Waiting twice as long helps nobody.


def test_nobody_answers() -> None:
    client = _client(FakeTavily(url="http://127.0.0.1:1"), timeout_seconds=1)
    with pytest.raises(WebSearchUnavailable):
        client.search(QUESTION)


def test_nothing_private_is_logged(tavily: FakeTavily, capsys: pytest.CaptureFixture[str]) -> None:
    _client(tavily).search(QUESTION)
    tavily.status_code = 400
    with pytest.raises(WebSearchUnavailable):
        _client(tavily).search(QUESTION)
    logs = capsys.readouterr().out
    assert "web_searched" in logs
    assert "400" in logs
    for private in ("revolution", "Revolution", "history.example", "test-key"):
        assert private not in logs


def test_without_a_key_there_is_no_web_search(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", "")
    get_settings.cache_clear()
    try:
        assert web_search.get_web_search() is None
    finally:
        get_settings.cache_clear()


# --- Web pages are written by strangers ---

TEXT = "A sentence that is long enough to be useful."


@pytest.mark.parametrize(
    ("url", "site"),
    [
        ("https://www.example.com/a?b=c#d", "example.com"),
        ("http://en.example.org:8080/wiki/%C3%A9", "en.example.org"),
        ("https://medium.example/@writer/post", "medium.example"),
        ("https://аpple.com/", "xn--pple-43d.com"),  # A Cyrillic "а" becomes visible.
        ("javascript:alert(1)", None),
        ("data:text/html,<script>alert(1)</script>", None),
        ("ftp://example.com/file", None),
        ("//example.com", None),
        ("https://bank.com@evil.example/", None),
        ("https://bank.com\\@evil.example/", None),
        ("https://bank.com\\.evil.example/", None),  # A browser goes to bank.com.
        ("https://exam ple.com/", None),
        ("https://example.com/\u202egpj.exe", None),
        ("java\nscript:alert(1)", None),
        ("http://localhost:8000/", None),
        ("http://192.168.0.1/reboot", None),
        ("http://[::1]/", None),
        ("http://[broken", None),
        ("https://a..example/", None),
        ("https://example.com/" + "x" * 2000, None),
        ("", None),
    ],
)
def test_only_normal_web_addresses(url: str, site: str | None) -> None:
    assert read_site(url) == site
    assert len(to_passages([WebPage(url, "Title", [TEXT])])) == (site is not None)


def test_page_text_is_cleaned() -> None:
    [passage] = to_passages(
        [
            WebPage(
                "https://a.example/",
                " A\u202e\n title ",
                ["  An\u200b  of\ufb01ce is a quiet place to study.\x00"],
            )
        ]
    )
    assert (passage.title, passage.content) == ("A title", "An office is a quiet place to study.")
    assert passage.name == "A title (a.example)"


def test_pieces_stay_separate_and_empty_ones_disappear() -> None:
    passages = to_passages([WebPage("https://a.example/", "", [TEXT, " ", "Menu", TEXT[2:]])])
    assert [p.content for p in passages] == [TEXT, TEXT[2:]]
    assert passages[0].title == "a.example"  # Without a title, the address is the name.
    # The same page is one place. Another page of the same website is not.
    [other] = to_passages([WebPage("https://a.example/2", "", [TEXT])])
    assert passages[0].place == passages[1].place != other.place


def test_too_much_text_is_cut() -> None:
    pages = [WebPage("https://a.example/", "T" * 500, ["word " * 5000] * 30)]
    passages = to_passages(pages)
    assert len(passages) == MAX_PASSAGES
    assert max(len(p.content) for p in passages) <= 3000
    assert len(passages[0].title) == 200
