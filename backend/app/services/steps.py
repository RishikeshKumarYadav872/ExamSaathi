"""Work that takes several seconds, tells how far it is, and can be stopped.

An answer needs about four slow steps. The functions that do them are generators: they `yield`
a Step before each slow part and `return` the result at the end. Whoever runs them decides what
to do with the progress. If nobody asks for the next step, the rest never happens, and that is
how the Stop button works.
"""

from collections.abc import Generator
from functools import lru_cache
from threading import BoundedSemaphore
from typing import Literal, NamedTuple

from app.core.config import get_settings
from app.core.errors import AppError

Stage = Literal["understanding", "searching", "writing", "checking", "saving"]


class Step(NamedTuple):
    """What starts now."""

    stage: Stage
    # Only for "writing": the names of the documents or websites that are being read.
    reading: tuple[str, ...] = ()


type Steps[T] = Generator[Step, None, T]


@lru_cache
def answer_slots() -> BoundedSemaphore:
    return BoundedSemaphore(get_settings().answers_at_once)


def with_slot[T](steps: Steps[T]) -> Steps[T]:
    """Refuses at once if too many answers are being written. Waiting in a line would only make
    everybody slower, and at the end nobody would get an answer."""
    slots = answer_slots()
    if not slots.acquire(blocking=False):
        raise AppError(
            "TOO_BUSY",
            "Many students are asking something right now. Please try again in a minute.",
            503,
            headers={"Retry-After": "30"},
        )
    try:
        return (yield from steps)
    finally:  # Also after an error, and after the student pressed Stop.
        slots.release()


def run[T](steps: Steps[T]) -> T:
    """Do all the work at once, without looking at the progress."""
    while True:
        try:
            next(steps)
        except StopIteration as done:
            result: T = done.value
            return result
