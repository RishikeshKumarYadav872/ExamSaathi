"""Google's real library against a fake server."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

import pytest

from app.core.config import get_settings
from app.core.errors import AppError
from app.providers import llm
from app.providers.llm import GeminiModel, LlmReply, LlmUnavailable
from app.services.chat import answer_unavailable
from app.services.model_calls import Usage
from tests.fake_gemini import FakeGemini, completed

SCHEMA = {"type": "object", "properties": {"a": {"type": "integer"}}}


@pytest.fixture
def gemini() -> Iterator[FakeGemini]:
    fake = FakeGemini(respond=lambda _: completed('{"a": 1}'))
    server = fake.start()
    yield fake
    server.shutdown()
    server.server_close()


@pytest.fixture
def pauses(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Notes how long we would wait, without waiting. Only in this one module: replacing
    time.sleep itself also changes it for the background threads of other libraries. One of them
    then ran without a pause, filled the memory and stopped the whole run."""
    noted: list[float] = []
    monkeypatch.setattr(llm, "sleep", noted.append)
    return noted


def _model(gemini: FakeGemini, timeout_seconds: float = 10) -> GeminiModel:
    return GeminiModel(
        "test-key",
        "gemini-test",
        timeout_seconds=timeout_seconds,
        max_output_tokens=500,
        base_url=gemini.url,
        retry_delay_seconds=0.01,
    )


def _ask(model: GeminiModel) -> LlmReply:
    return model.generate_json(instructions="Be short.", data="private notes", schema=SCHEMA)


def test_what_we_send_and_get_back(gemini: FakeGemini) -> None:
    # 20 output tokens + 3 thinking tokens, because both cost money.
    assert _ask(_model(gemini)) == LlmReply('{"a": 1}', "gemini-test", 100, 23)
    request = gemini.requests[0]
    assert request["model"] == "gemini-test"
    assert request["system_instruction"] == "Be short."
    assert request["input"] == "private notes"
    assert request["response_format"]["schema"] == SCHEMA
    assert request["generation_config"]["max_output_tokens"] == 500
    assert request["store"] is False  # Google must not keep the student's text for later.
    assert "tools" not in request
    assert gemini.api_keys == ["test-key"]


@pytest.mark.parametrize(
    ("status_code", "requests"),
    # Trying again helps when the service is busy, but not when the request itself is wrong.
    [(429, 3), (500, 3), (503, 3), (400, 1), (401, 1), (403, 1), (404, 1)],
)
def test_errors(gemini: FakeGemini, status_code: int, requests: int) -> None:
    gemini.status_code = status_code
    with pytest.raises(LlmUnavailable):
        _ask(_model(gemini))
    assert len(gemini.requests) == requests


@pytest.mark.parametrize("retry_after", ["80280", "9"])
def test_we_do_not_sleep_until_the_free_calls_of_the_next_day(
    gemini: FakeGemini, pauses: list[float], retry_after: str
) -> None:
    """The real service answered with 80280 seconds, and Google's library slept for 22 hours."""
    gemini.status_code, gemini.retry_after = 429, retry_after
    with pytest.raises(LlmUnavailable) as error:
        _ask(_model(gemini))
    assert error.value.limit_reached
    assert pauses == []
    assert error.value.wait_seconds == float(retry_after)
    assert len(gemini.requests) == 1


def test_the_student_is_told_when_trying_again_soon_is_useless() -> None:
    busy = answer_unavailable(Usage(), LlmUnavailable())
    limit = answer_unavailable(Usage(), LlmUnavailable(limit_reached=True))
    assert busy.message.endswith("Please try again in a minute.")
    assert limit.message.endswith("Please try again later.")
    assert busy.details is None
    assert limit.details is None  # Google did not say how long, so we do not guess.


@pytest.mark.parametrize(("asked", "expected"), [(77_472, 77_532), (10**9, 86_400)])
def test_the_student_is_told_when_the_free_calls_come_back(asked: int, expected: int) -> None:
    error = answer_unavailable(Usage(), LlmUnavailable(limit_reached=True, wait_seconds=asked))
    assert error.details is not None
    wait = datetime.fromisoformat(error.details["retry_at"]) - datetime.now(UTC)
    assert wait.total_seconds() == pytest.approx(expected, abs=5)


def test_a_short_wait_is_respected(gemini: FakeGemini, pauses: list[float]) -> None:
    gemini.status_code, gemini.retry_after = 429, "7"
    with pytest.raises(LlmUnavailable) as error:
        _ask(_model(gemini))
    assert not error.value.limit_reached
    assert pauses == [7, 7]
    assert len(gemini.requests) == 3


def test_a_wait_that_we_cannot_read_is_ignored(gemini: FakeGemini) -> None:
    gemini.status_code, gemini.retry_after = 503, "Fri, 01 Jan 2027 08:00:00 GMT"
    with pytest.raises(LlmUnavailable):
        _ask(_model(gemini))
    assert len(gemini.requests) == 3


def test_the_second_attempt_can_succeed(gemini: FakeGemini) -> None:
    def work_from_now_on(_: Any) -> dict[str, Any]:
        return completed('{"a": 2}')

    gemini.status_code = 503
    original = gemini.requests

    class Recovers(list[Any]):
        def append(self, request: Any) -> None:
            super().append(request)
            if len(self) == 2:
                gemini.status_code = 200

    gemini.requests = Recovers(original)
    gemini.respond = work_from_now_on
    assert _ask(_model(gemini)).text == '{"a": 2}'
    assert len(gemini.requests) == 2


def test_errors_never_put_the_students_text_in_our_logs(
    gemini: FakeGemini, capsys: pytest.CaptureFixture[str]
) -> None:
    gemini.status_code = 400
    with pytest.raises(LlmUnavailable):
        _ask(_model(gemini))
    logs = capsys.readouterr().out
    assert "llm_failed" in logs
    assert "400" in logs
    assert "private notes" not in logs
    assert "test-key" not in logs


def test_a_slow_service_does_not_block_us_forever(gemini: FakeGemini) -> None:
    gemini.delay_seconds = 1
    with pytest.raises(LlmUnavailable):
        _ask(_model(gemini, timeout_seconds=0.2))


def test_nobody_answers(gemini: FakeGemini) -> None:
    gemini.url = "http://127.0.0.1:1"
    with pytest.raises(LlmUnavailable):
        _ask(_model(gemini, timeout_seconds=1))


@pytest.mark.parametrize(
    "reply",
    [
        completed('{"a": 1}', status="incomplete"),  # Cut off: the end is missing.
        completed("", status="failed", errors=[{"code": "safety", "message": "private notes"}]),
        completed(""),
        {},
    ],
)
def test_a_success_without_a_full_answer_is_an_error(
    gemini: FakeGemini, reply: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    gemini.respond = lambda _: reply
    with pytest.raises(LlmUnavailable):
        _ask(_model(gemini))
    assert "private notes" not in capsys.readouterr().out


def test_missing_token_counts_are_not_a_crash(gemini: FakeGemini) -> None:
    gemini.respond = lambda _: completed('{"a": 1}', usage=None)
    assert _ask(_model(gemini)) == LlmReply('{"a": 1}', "gemini-test", 0, 0)


def test_many_students_at_the_same_moment(gemini: FakeGemini) -> None:
    gemini.respond = lambda request: completed(request["input"])
    model = _model(gemini)

    def ask(number: int) -> str:
        data = f"question {number}"
        return model.generate_json(instructions="", data=data, schema=SCHEMA).text

    with ThreadPoolExecutor(20) as pool:
        assert list(pool.map(ask, range(100))) == [f"question {n}" for n in range(100)]


def test_without_a_key_answering_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    try:
        with pytest.raises(AppError) as error:
            llm.get_llm()
    finally:
        get_settings.cache_clear()
    assert error.value.code == "ANSWERS_NOT_CONFIGURED"
