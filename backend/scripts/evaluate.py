"""Measures how well we find passages, answer questions and check statements.

    uv run python scripts/evaluate.py search     # Four ways to search. Free, stays on your PC.
    uv run python scripts/evaluate.py answers    # Gemini answers and grades. Needs a key.
    uv run python scripts/evaluate.py checker    # Only the step that checks statements.

It needs no database and saves a file in evaluation/results/. The admin page of the app starts
the same measurements and saves them in the database. The documents were written for this
project, so sending them to Gemini is fine.

If the free calls of a day are used up, "answers" stops. Continue later with the same file:

    uv run python scripts/evaluate.py answers --continue evaluation/results/<file>.json
"""

import argparse
import json
import subprocess
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, get_args

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.core.errors import AppError  # noqa: E402
from app.evaluation.dataset import FOLDER, Strict, load_dataset  # noqa: E402
from app.evaluation.library import Library, Method, get_library, method_of_app  # noqa: E402
from app.evaluation.measures import (  # noqa: E402
    AnswerScore,
    AnswerSummary,
    SearchSummary,
    summarize_answers,
    summarize_search,
)
from app.evaluation.runner import (  # noqa: E402
    PacedModel,
    describe_settings,
    judge_answer,
    measure_answer,
    measure_search,
    warm_up,
)
from app.providers.llm import (  # noqa: E402
    LanguageModel,
    LlmUnavailable,
    get_judge_llm,
    get_llm,
)
from app.repositories.chunks import SearchHit  # noqa: E402
from app.services.model_calls import Usage  # noqa: E402
from app.services.sources import DOCUMENTS  # noqa: E402
from app.services.verification import Statement, check, locate  # noqa: E402


class Case(Strict):
    """A statement with a real quote, to test the checker without the writer."""

    id: str
    part: str
    statement: str
    document: str
    quote: str
    supported: bool
    conflict: bool


class Cases(Strict):
    version: str
    note: str
    cases: list[Case]


def load_cases() -> list[Case]:
    return Cases.model_validate_json((FOLDER / "statements.json").read_text("utf-8")).cases


# --- search ---


def run_search() -> None:
    warm_up()
    library = get_library()
    questions = [q for q in load_dataset().questions if q.evidence]
    print(f"{len(questions)} questions, {len(library)} passages\n")
    rows = [(question, measure_search(library, question)) for question in questions]
    summary = summarize_search(rows)
    for part in summary.search:
        _print_search(part)
    results = {q.id: {m: s.model_dump() for m, s in scores.items()} for q, scores in rows}
    target = _new_file("search")
    _save(target, "search", {}, summary.model_dump(mode="json"), results)
    print(f"\nSaved in {target}")


def _print_search(summary: SearchSummary) -> None:
    print(f"{summary.split} ({summary.questions} questions)")
    for method, s in summary.methods.items():
        print(
            f"  {method:9} recall@1 {s.recall_1:.3f}  @3 {s.recall_3:.3f}  @8 {s.recall_8:.3f}"
            f"  precision@8 {s.precision_8:.3f}  MRR {s.reciprocal_rank:.3f}"
            f"  {s.latency.average_ms:.0f} ms"
        )
    for c in summary.comparisons:
        print(
            f"    {c.second} against {c.first}, {c.measure}: {c.better} better, {c.worse} worse,"
            f" difference {c.difference:+.3f}, probably between {c.interval_95}"
        )


# --- answers ---


def run_answers(method: Method, with_judge: bool, earlier: Path | None) -> None:
    pause = get_settings().evaluation_seconds_between_calls
    llm, judge_llm = PacedModel(get_llm(), pause), PacedModel(get_judge_llm(), pause)
    options: dict[str, Any] = {"method": method, "with_judge": with_judge}
    scores: dict[str, AnswerScore] = {}
    if earlier:
        saved = json.loads(earlier.read_text("utf-8"))
        options = {name: saved[name] for name in options}
        if saved["settings"] != describe_settings():
            sys.exit("The settings changed, so the rest would not fit the first part.")
        scores = {i: AnswerScore.model_validate(s) for i, s in saved["results"].items()}
    target = earlier or _new_file("answers")
    warm_up()
    library = get_library()
    questions = load_dataset().questions
    for question in questions:
        score = scores.get(question.id)
        try:
            if score is None:
                score = measure_answer(llm, library, question, options["method"])
                scores[question.id] = score
                print(f"[{'; '.join(score.problems) or 'ok'}] {question.id}: {question.question}")
                print(f"    {score.text}\n")
            if options["with_judge"] and score.judge is None:
                score.judge = judge_answer(judge_llm, library, question, score, options["method"])
        except LlmUnavailable:
            print(f"\nGemini does not answer. Continue later with --continue {target}")
            break
        finally:  # After every question, so nothing is lost and paid twice.
            summary = summarize_answers([(q, scores[q.id]) for q in questions if q.id in scores])
            results = {id_: score.model_dump(mode="json") for id_, score in scores.items()}
            _save(target, "answers", options, summary.model_dump(mode="json"), results)
    for part in summary.answers:
        _print_answers(part)
    print(f"Saved in {target}")


def _print_answers(summary: AnswerSummary) -> None:
    print(f"\n{summary.split}")
    print(summary.model_dump_json(indent=2, exclude={"split"}))


# --- checker ---


def prepare(case: Case, passages: Sequence[SearchHit]) -> Statement:
    for number, passage in enumerate(passages, start=1):
        if passage.document_name == case.document:
            evidence = locate(passages, number, case.quote)
            if evidence:
                return Statement(case.statement, [evidence])
    raise ValueError(f"The quote of {case.id} is not in the passages.")


def grade_case(llm: LanguageModel, library: Library, case: Case) -> str:
    """Two opposite mistakes: letting wrong statements through, and removing good ones."""
    passages = library.search(case.part, get_settings().answer_passages)
    statement = prepare(case, passages)
    try:
        checked = check(llm, Usage(), [case.part], [statement], passages, DOCUMENTS)
    except LlmUnavailable:
        return "no reply from the service"
    kept, conflict = bool(checked.statements), bool(checked.conflicts)
    if kept != case.supported:
        return "wrongly accepted" if kept else "wrongly removed"
    if conflict != case.conflict:
        return "false conflict" if conflict else "missed conflict"
    return "ok"


def run_checker() -> None:
    llm = PacedModel(get_llm(), get_settings().evaluation_seconds_between_calls)
    library = get_library()
    results = {}
    for case in load_cases():
        results[case.id] = grade_case(llm, library, case)
        print(f"[{results[case.id]}] {case.id}: {case.statement}")
    values = list(results.values())
    summary = {name: values.count(name) for name in sorted(set(values))}
    print(json.dumps(summary, indent=2))
    target = _new_file("checker")
    _save(target, "checker", {}, summary, results)
    print(f"Saved in {target}")


# --- files ---


def _new_file(kind: str) -> Path:
    return FOLDER / "results" / f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{kind}.json"


def _save(
    target: Path,
    kind: str,
    options: dict[str, Any],
    summary: dict[str, Any],
    results: dict[str, Any],
) -> None:
    commit = ["git", "describe", "--always", "--dirty"]  # "-dirty": there were unsaved changes.
    report = {
        "time": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": subprocess.run(commit, capture_output=True, text=True).stdout.strip(),  # noqa: S603
        "kind": kind,
        **options,
        "settings": describe_settings(),
        "summary": summary,
        "results": results,
    }
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", "utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("kind", choices=["search", "answers", "checker"])
    parser.add_argument(
        "--method",
        choices=get_args(Method),
        default=method_of_app(get_settings()),
        help="how passages are found, only for answers",
    )
    parser.add_argument("--no-judge", action="store_true", help="skip the grades of RAGAS")
    parser.add_argument("--continue", dest="earlier", type=Path, help="file of an earlier run")
    options = parser.parse_args()
    try:
        if options.kind == "search":
            run_search()
        elif options.kind == "answers":
            run_answers(options.method, not options.no_judge, options.earlier)
        else:
            run_checker()
    except AppError:
        sys.exit("No GEMINI_API_KEY in .env. Only 'search' works without one.")


if __name__ == "__main__":
    main()
