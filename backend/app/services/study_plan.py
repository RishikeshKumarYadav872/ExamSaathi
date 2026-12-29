"""Decides which parts of a document are read, before the language model is asked.

A language model reads a long text badly: it skips the middle and stops early. So we give it
one part at a time. The plan is stored, and work that was interrupted continues where it was.
"""

import math
import random
from collections.abc import Sequence
from typing import Any, NamedTuple

from pydantic import BaseModel

from app.services.study_content import StudyKind

# How many facts we ask for in each part. Fewer can come back.
POINTS_IN_CHAPTERS = 5
POINTS_IN_NOTES = 8
POINTS_IN_OVERVIEW = 12
# Each part of a quiz costs two calls, so a part gives about two questions, not one.
QUESTIONS_PER_PART = 2


class Position(NamedTuple):
    """Where one passage is."""

    chunk_index: int
    page_number: int


class Section(BaseModel):
    title: str | None  # None: only page numbers are known.
    first_page: int
    last_page: int


class Part(BaseModel):
    section: int  # Position in the list of sections.
    first_chunk: int
    last_chunk: int
    wanted: int


class Plan(BaseModel):
    sections: list[Section]
    parts: list[Part]
    # Reading a whole document gives too many facts for an overview.
    choose_best: bool = False

    @property
    def steps(self) -> int:
        # A comparison searches instead of reading, so it has no parts, and one step.
        return max(1, len(self.parts) + self.choose_best)


def make_plan(
    kind: StudyKind,
    passages: Sequence[Position],
    chapters: Sequence[dict[str, Any]],
    *,
    question_count: int | None,
    part_size: int,
    max_parts: int,
) -> Plan:
    """`passages` has at least one, in the order of the document."""
    if question_count is not None:
        return _plan_questions(passages, question_count, part_size)
    if kind == "overview":
        parts = _split(passages, part_size)
        wanted = POINTS_IN_OVERVIEW
        if len(parts) > 1:
            # Together about twice as many as we keep, so that there is a real choice.
            wanted = min(8, max(3, math.ceil(2 * POINTS_IN_OVERVIEW / len(parts))))
        return Plan(
            sections=[_section(None, passages)],
            parts=[_part(0, part, wanted) for part in parts],
            choose_best=len(parts) > 1,
        )
    wanted = POINTS_IN_CHAPTERS if kind == "chapters" else POINTS_IN_NOTES
    groups = _by_chapter(passages, chapters)
    plan = [_split(group, part_size) for _, group in groups]
    if not chapters or sum(len(parts) for parts in plan) > max_parts:
        # Nothing to go by, or so many tiny chapters that they would cost too many calls.
        groups = [(None, part) for part in _split(passages, part_size)]
        plan = [[group] for _, group in groups]
    return Plan(
        sections=[_section(title, group) for title, group in groups],
        parts=[_part(i, part, wanted) for i, parts in enumerate(plan) for part in parts],
    )


def _plan_questions(passages: Sequence[Position], count: int, part_size: int) -> Plan:
    parts = _split(passages, part_size)
    wanted_parts = math.ceil(count / QUESTIONS_PER_PART)
    if len(parts) > wanted_parts:
        # One from each stretch of the document. Chance decides which one, so that the next
        # quiz about this document is a different one.
        borders = [round(i * len(parts) / wanted_parts) for i in range(wanted_parts + 1)]
        parts = [
            parts[random.randrange(start, end)]  # noqa: S311 - no secret
            for start, end in zip(borders, borders[1:], strict=False)
        ]
    shares = [count // len(parts) + (i < count % len(parts)) for i in range(len(parts))]
    return Plan(
        sections=[_section(None, passages)],
        parts=[_part(0, part, share) for part, share in zip(parts, shares, strict=True) if share],
    )


def _split(passages: Sequence[Position], size: int) -> list[Sequence[Position]]:
    """Parts of about the same size, so that the last one is not tiny."""
    count = math.ceil(len(passages) / size)
    borders = [round(i * len(passages) / count) for i in range(count + 1)]
    return [passages[start:end] for start, end in zip(borders, borders[1:], strict=False)]


def _by_chapter(
    passages: Sequence[Position], chapters: Sequence[dict[str, Any]]
) -> list[tuple[str | None, Sequence[Position]]]:
    """Passages before the first chapter get no title. Chapters without text are left out."""
    starts = [(None, 1), *((str(c["title"]), int(c["first_page"])) for c in chapters)]
    ends = [page for _, page in starts[1:]]
    groups = [
        (
            title,
            [
                p
                for p in passages
                if p.page_number >= start and (end is None or p.page_number < end)
            ],
        )
        for (title, start), end in zip(starts, [*ends, None], strict=True)
    ]
    return [(title, group) for title, group in groups if group]


def _section(title: str | None, passages: Sequence[Position]) -> Section:
    return Section(
        title=title, first_page=passages[0].page_number, last_page=passages[-1].page_number
    )


def _part(section: int, passages: Sequence[Position], wanted: int) -> Part:
    return Part(
        section=section,
        first_chunk=passages[0].chunk_index,
        last_chunk=passages[-1].chunk_index,
        wanted=wanted,
    )
