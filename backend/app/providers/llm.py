"""The language model that writes answers.

The rest of the app only knows `LanguageModel`, so tests can use a fake one, and we can
change the provider without touching the answer rules.
"""

import time
from functools import lru_cache
from typing import Any, NamedTuple, Protocol, cast

import structlog
from google import genai
from google.genai import types

# The library has no public name for its errors yet. Our tests run the real library against
# a fake server, so an update that moves these classes cannot go unnoticed.
from google.genai._interactions_errors import APIError, APIStatusError
from google.genai.interactions import Interaction

from app.core.config import get_settings
from app.core.errors import AppError

logger = structlog.get_logger()

# Google advises more attempts only for "too busy" and server errors, and the library does
# exactly that. A wrong key or a bad request is never repeated.
ATTEMPTS = 3


class LlmReply(NamedTuple):
    text: str
    model: str
    input_tokens: int
    output_tokens: int  # Includes thinking tokens, because they cost the same.


class LlmUnavailable(Exception):
    """No usable reply. This says nothing about what is in the student's documents."""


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
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                base_url=base_url,
                timeout=round(timeout_seconds * 1000),
                retry_options=types.HttpRetryOptions(
                    attempts=ATTEMPTS, initial_delay=retry_delay_seconds, max_delay=8
                ),
            ),
        )

    def generate_json(self, *, instructions: str, data: str, schema: dict[str, Any]) -> LlmReply:
        started = time.monotonic()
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
        except APIError as exc:
            # Never log the error text: it can repeat parts of the request.
            status = exc.status_code if isinstance(exc, APIStatusError) else None
            logger.error(
                "llm_failed",
                error_type=type(exc).__name__,
                status_code=status,
                duration_ms=round((time.monotonic() - started) * 1000),
            )
            raise LlmUnavailable from exc
        reply = cast(Interaction, result)  # Without stream=True it is never a stream.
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
