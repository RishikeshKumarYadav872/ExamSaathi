"""Asks the language model for a small form, and refuses replies that do not fit it."""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import structlog
from pydantic import BaseModel, ValidationError

from app.providers.llm import LanguageModel, LlmUnavailable

logger = structlog.get_logger()


@dataclass
class Usage:
    """Adds up all calls for one question, also the ones whose reply was not usable."""

    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    # From time.monotonic(). After it, no new call starts. Empty for work in the background.
    deadline: float | None = None


def ask_model[Form: BaseModel](
    llm: LanguageModel,
    usage: Usage,
    *,
    instructions: str,
    data: dict[str, Any],
    form: type[Form],
    is_usable: Callable[[Form], bool] = lambda _: True,
) -> Form:
    """Raises LlmUnavailable if two replies in a row are not usable, or if it is too late."""
    # JSON puts every text in its own quoted field. A passage can contain any characters, but
    # it cannot end its field early and pretend to be the question or a rule.
    text = json.dumps(data, ensure_ascii=False)
    schema = form.model_json_schema()
    for _ in range(2):  # A reply in the wrong shape gets one more chance.
        if usage.deadline is not None and time.monotonic() > usage.deadline:
            logger.error("answer_too_slow", form=form.__name__)
            raise LlmUnavailable
        reply = llm.generate_json(instructions=instructions, data=text, schema=schema)
        usage.model = reply.model
        usage.input_tokens += reply.input_tokens
        usage.output_tokens += reply.output_tokens
        try:
            filled = form.model_validate_json(reply.text)
        except ValidationError:
            continue  # Do not log the error: it repeats the reply.
        if is_usable(filled):
            return filled
    logger.error("llm_reply_invalid", form=form.__name__)
    raise LlmUnavailable


def one_line(text: str) -> str:
    """PostgreSQL cannot store \\x00, and line breaks have a meaning in our answers."""
    return " ".join(text.replace("\x00", "").split())
