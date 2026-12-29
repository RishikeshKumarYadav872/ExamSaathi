"""Work that takes several seconds, tells how far it is, and can be stopped.

An answer needs about four slow steps. The functions that do them are generators: they `yield`
a Step before each slow part and `return` the result at the end. Whoever runs them decides what
to do with the progress. If nobody asks for the next step, the rest never happens, and that is
how the Stop button works.
"""

from collections.abc import Generator
from typing import Literal, NamedTuple

Stage = Literal["understanding", "searching", "writing", "checking", "saving"]


class Step(NamedTuple):
    """What starts now."""

    stage: Stage
    # Only for "writing": the names of the documents or websites that are being read.
    reading: tuple[str, ...] = ()


type Steps[T] = Generator[Step, None, T]


def run[T](steps: Steps[T]) -> T:
    """Do all the work at once, without looking at the progress."""
    while True:
        try:
            next(steps)
        except StopIteration as done:
            result: T = done.value
            return result
