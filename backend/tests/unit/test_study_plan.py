import pytest

from app.services.study_content import StudyKind
from app.services.study_plan import Plan, Position, make_plan

CHAPTERS = [{"title": "Lists", "first_page": 3}, {"title": "Trees", "first_page": 7}]


def pages(count: int) -> list[Position]:
    """Two passages on every page."""
    return [Position(i, i // 2 + 1) for i in range(count * 2)]


def plan(kind: StudyKind, passages: list[Position], chapters: object = (), **options: int) -> Plan:
    settings = {"question_count": None, "part_size": 4, "max_parts": 10, **options}
    return make_plan(kind, passages, chapters, **settings)  # type: ignore[arg-type]


def chunks(plan: Plan) -> list[tuple[int, int]]:
    return [(part.first_chunk, part.last_chunk) for part in plan.parts]


def sections(plan: Plan) -> list[tuple[str | None, int, int]]:
    return [(s.title, s.first_page, s.last_page) for s in plan.sections]


@pytest.mark.parametrize("kind", ["overview", "chapters", "notes"])
@pytest.mark.parametrize("count", [1, 2, 3, 7, 19, 20])
def test_a_summary_reads_every_passage_exactly_once(kind: StudyKind, count: int) -> None:
    for chapters in ([], CHAPTERS):
        result = plan(kind, pages(count), chapters)
        read = [n for first, last in chunks(result) for n in range(first, last + 1)]
        assert read == list(range(count * 2))
        assert all(last - first < 4 for first, last in chunks(result))


def test_a_long_overview_ends_with_choosing() -> None:
    long = plan("overview", pages(8))
    assert (len(long.parts), long.choose_best, long.steps) == (4, True, 5)
    assert sum(part.wanted for part in long.parts) == 24  # Twice as many as we keep.
    short = plan("overview", pages(2))
    assert (len(short.parts), short.choose_best, short.steps) == (1, False, 1)
    assert short.parts[0].wanted == 12


def test_chapters_have_their_own_sections() -> None:
    result = plan("chapters", pages(9), CHAPTERS)
    # The pages before the first chapter are not lost.
    assert sections(result) == [(None, 1, 2), ("Lists", 3, 6), ("Trees", 7, 9)]
    assert [part.section for part in result.parts] == [0, 1, 1, 2, 2]
    assert {part.wanted for part in result.parts} == {5}
    assert {part.wanted for part in plan("notes", pages(9), CHAPTERS).parts} == {8}


def test_a_comparison_is_one_step_without_parts() -> None:
    assert Plan(sections=[], parts=[]).steps == 1


def test_a_chapter_without_text_is_left_out() -> None:
    passages = [p for p in pages(9) if not 3 <= p.page_number <= 6]
    assert sections(plan("notes", passages, CHAPTERS)) == [(None, 1, 2), ("Trees", 7, 9)]


def test_only_the_chosen_pages_count() -> None:
    passages = [p for p in pages(9) if 4 <= p.page_number <= 5]
    assert sections(plan("notes", passages, CHAPTERS)) == [("Lists", 4, 5)]


def test_without_chapters_each_part_is_a_section() -> None:
    assert sections(plan("chapters", pages(4))) == [(None, 1, 2), (None, 3, 4)]


def test_too_many_tiny_chapters_are_replaced_by_pages() -> None:
    tiny = [{"title": f"T{n}", "first_page": n} for n in range(1, 21)]
    result = plan("chapters", pages(20), tiny)
    assert len(result.parts) == 10
    assert {section.title for section in result.sections} == {None}


@pytest.mark.parametrize(("count", "parts"), [(1, 1), (2, 1), (5, 3), (10, 5), (30, 10)])
def test_a_quiz_reads_only_as_much_as_it_needs(count: int, parts: int) -> None:
    result = plan("multiple_choice", pages(20), question_count=count)
    assert len(result.parts) == parts
    assert sum(part.wanted for part in result.parts) == count
    # From the whole document, not only its beginning.
    stretch = 40 / parts
    assert all(
        i * stretch - 4 <= first <= (i + 1) * stretch for i, (first, _) in enumerate(chunks(result))
    )


def test_another_quiz_reads_other_parts() -> None:
    plans = {tuple(chunks(plan("flashcards", pages(50), question_count=4))) for _ in range(30)}
    assert len(plans) > 1


def test_more_parts_than_questions_is_fine() -> None:
    result = plan("short_answer", pages(20), question_count=1)
    assert [part.wanted for part in result.parts] == [1]
