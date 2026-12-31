"""The language model that writes answers.

The rest of the app only knows `LanguageModel`, so tests can use a fake one, and we can
change the provider without touching the answer rules.
"""

import random
from datetime import timedelta
from functools import lru_cache
from time import monotonic, sleep
from typing import Any, NamedTuple, Protocol, cast

import structlog
from google import genai
from google.genai import types

# The library has no public name for its errors yet. Our tests run the real library against
# a fake server, so an update that moves these classes cannot go unnoticed.
from google.genai._interactions_errors import APIConnectionError, APIError, APIStatusError
from google.genai.interactions import Interaction

from app.core.config import get_settings
from app.core.errors import AppError

logger = structlog.get_logger()

# More attempts help only if the service is busy or broken. A wrong key or a bad request is
# never repeated.
ATTEMPTS = 3
_WORTH_REPEATING = {408, 409, 429, 500, 502, 503, 504}
LONGEST_PAUSE_SECONDS = 8.0


class LlmReply(NamedTuple):
    text: str
    model: str
    input_tokens: int
    output_tokens: int  # Includes thinking tokens, because they cost the same.


# With the free calls of a day used up, Google tells us how long to wait. Never believe more.
LONGEST_WAIT = timedelta(days=1)
# Their clock and ours can differ a little.
WAIT_RESERVE = timedelta(minutes=1)


class LlmUnavailable(Exception):
    """No usable reply. This says nothing about what is in the student's documents."""

    def __init__(self, *, limit_reached: bool = False, wait_seconds: float = 0) -> None:
        super().__init__()
        # Google wants us to wait for a long time, usually until the next day.
        self.limit_reached = limit_reached
        # How long, if Google said it. Before that, every try is useless.
        self.wait_seconds = wait_seconds


class LanguageModel(Protocol):
    def generate_json(self, *, instructions: str, data: str, schema: dict[str, Any]) -> LlmReply:
        """Ask for JSON in the given shape. Raises LlmUnavailable if there is no full reply."""


class GeminiModel:
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        timeout_seconds: float,
        max_output_tokens: int,
        base_url: str | None = None,
        retry_delay_seconds: float = 1,
    ) -> None:
        self._model = model
        self._max_output_tokens = max_output_tokens
        self._retry_delay_seconds = retry_delay_seconds
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                base_url=base_url,
                timeout=round(timeout_seconds * 1000),
                # We repeat calls ourselves. The library sleeps as long as the service asks
                # for, and with the free calls of a day used up, that was 22 hours.
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    def generate_json(self, *, instructions: str, data: str, schema: dict[str, Any]) -> LlmReply:
        reply = self._create(instructions, data, schema)
        # A cut-off answer also arrives as a success, with the status "incomplete".
        if reply.status != "completed" or not reply.output_text:
            codes = [str(error.code) for error in reply.errors or []]
            logger.error("llm_failed", reply_status=str(reply.status), error_codes=codes)
            raise LlmUnavailable
        usage = reply.usage
        return LlmReply(
            text=reply.output_text,
            model=self._model,
            input_tokens=(usage and usage.total_input_tokens) or 0,
            output_tokens=((usage and usage.total_output_tokens) or 0)
            + ((usage and usage.total_thought_tokens) or 0),
        )

    def _create(self, instructions: str, data: str, schema: dict[str, Any]) -> Interaction:
        started = monotonic()
        for attempt in range(1, ATTEMPTS + 1):
            try:
                result = self._client.interactions.create(
                    model=self._model,
                    system_instruction=instructions,
                    input=data,
                    response_format={
                        "type": "text",
                        "mime_type": "application/json",
                        "schema": schema,
                    },
                    generation_config={"max_output_tokens": self._max_output_tokens},
                    # Otherwise Google keeps the student's text for days, so that a chat can be
                    # continued there. We keep the chat ourselves.
                    store=False,
                    automatic_continuation=False,
                )
                return cast(Interaction, result)  # Without stream=True it is never a stream.
            except APIError as exc:
                asked = _asked_to_wait(exc)
                limit_reached = asked is not None and asked > LONGEST_PAUSE_SECONDS
                if attempt < ATTEMPTS and _is_worth_repeating(exc) and not limit_reached:
                    pause = self._retry_delay_seconds * 2 ** (attempt - 1)
                    # A little luck, so that many waiting students do not all come back at once.
                    pause *= random.uniform(0.75, 1)  # noqa: S311
                    sleep(min(pause, LONGEST_PAUSE_SECONDS) if asked is None else asked)
                    continue
                # Never log the error text: it can repeat parts of the request.
                logger.error(
                    "llm_failed",
                    error_type=type(exc).__name__,
                    status_code=exc.status_code if isinstance(exc, APIStatusError) else None,
                    asked_to_wait_seconds=asked,
                    attempts=attempt,
                    duration_ms=round((monotonic() - started) * 1000),
                )
                raise LlmUnavailable(limit_reached=limit_reached, wait_seconds=asked or 0) from exc
        raise AssertionError("The last attempt returns or raises.")


def _is_worth_repeating(error: APIError) -> bool:
    if isinstance(error, APIStatusError):
        return error.status_code in _WORTH_REPEATING
    return isinstance(error, APIConnectionError)


def _asked_to_wait(error: APIError) -> float | None:
    """The seconds in "Retry-After". It can also be a date, which Google does not use here."""
    if not isinstance(error, APIStatusError):
        return None
    try:
        return max(0.0, float(error.response.headers.get("retry-after", "")))
    except ValueError:
        return None


@lru_cache
def _gemini(timeout_seconds: float, max_output_tokens: int, model: str = "") -> GeminiModel:
    settings = get_settings()
    return GeminiModel(
        settings.gemini_api_key.get_secret_value(),
        model or settings.gemini_model,
        timeout_seconds=timeout_seconds,
        max_output_tokens=max_output_tokens,
        base_url=settings.gemini_base_url or None,
    )


def get_llm() -> LanguageModel:
    """The app also runs without a key. Then everything works except writing answers."""
    if not get_settings().gemini_api_key.get_secret_value():
        raise AppError(
            "ANSWERS_NOT_CONFIGURED", "Answering questions is not set up on this server.", 503
        )
    settings = get_settings()
    return _gemini(settings.gemini_timeout_seconds, settings.gemini_max_output_tokens)


def get_study_llm() -> LanguageModel:
    """For the study worker. Its replies are longer, and nobody waits for them."""
    settings = get_settings()
    return _gemini(settings.study_timeout_seconds, settings.study_max_output_tokens)


def get_judge_llm() -> LanguageModel:
    """Grades answers in an evaluation."""
    settings = get_settings()
    return _gemini(
        settings.study_timeout_seconds,
        settings.study_max_output_tokens,
        settings.evaluation_judge_model,
    )
