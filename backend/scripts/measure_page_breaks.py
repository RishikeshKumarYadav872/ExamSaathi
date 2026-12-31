"""Does Gemini get to read both halves of a sentence that continues on the next page?

    uv run python scripts/measure_page_breaks.py             # Free, and stays on your PC.
    uv run python scripts/measure_page_breaks.py --answers   # Real answers. Needs a Gemini key.

No sentence of our sample documents crosses a page. So this makes the hard case: it starts a
new page in the middle of sentences that answer our questions.

With --answers, Gemini answers every question whose sentence the search alone finds only in
part: once with those passages, once with the other halves. It saves a file in
evaluation/results/ after every question.
"""

import argparse
import json
import subprocess
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.core.errors import AppError  # noqa: E402
from app.evaluation.dataset import FOLDER, Question, load_dataset, load_documents  # noqa: E402
from app.evaluation.library import Library, Method, method_of_app  # noqa: E402
from app.evaluation.runner import PacedModel, describe_settings, measure_answer  # noqa: E402
from app.providers.llm import LanguageModel, LlmUnavailable, get_llm  # noqa: E402
from app.repositories.chunks import PagePassage, SearchHit  # noqa: E402

type Passages = Sequence[SearchHit | PagePassage]


class Cut(NamedTuple):
    question: Question
    document: str
    left: str
    right: str

    def is_whole_in(self, passages: Passages) -> bool:
        texts = [flat(p.content) for p in passages if p.document_name == self.document]
        return any(t.endswith(self.left) for t in texts) and any(
            t.startswith(self.right) for t in texts
        )


class SearchOnly(Library):
    """How it was before."""

    def search_whole_sentences(
        self, question: str, limit: int, method: Method | None = None
    ) -> list[SearchHit | PagePassage]:
        return list(self.search(question, limit, method))


def flat(text: str) -> str:
    return " ".join(text.split())


def cut_documents() -> tuple[dict[str, list[str]], list[Cut]]:
    documents = {name: [flat(page) for page in pages] for name, pages in load_documents().items()}
    cuts = []
    for question in load_dataset().questions:
        for evidence in question.evidence:
            quote = flat(evidence.quote)
            middle = quote.find(" ", len(quote) // 2)
            left, right = quote[:middle], quote[middle + 1 :]
            pages = documents[evidence.document]
            place = next((i for i, page in enumerate(pages) if quote in page), None)
            if middle == -1 or place is None:  # A single word, or cut for another question.
                continue
            before, after = pages[place].split(quote, 1)
            pages[place : place + 1] = [before + left, right + after]
            cuts.append(Cut(question, evidence.document, left, right))
    return documents, cuts


def measure_reading(library: Library, cuts: Sequence[Cut]) -> list[Question]:
    """Returns the questions for which the search alone does not find both halves."""
    limit = get_settings().answer_passages
    before, now, added = 0, 0, 0
    affected: dict[str, Question] = {}
    missed = []
    for cut in cuts:
        hits = library.search(cut.question.full_question, limit)
        passages = library.search_whole_sentences(cut.question.full_question, limit)
        added += len(passages) - len(hits)
        if cut.is_whole_in(hits):
            before += 1
        else:
            affected[cut.question.id] = cut.question
        if cut.is_whole_in(passages):
            now += 1
        else:
            missed.append(f"{cut.left} | {cut.right}")
    print(f"{len(cuts)} cut sentences, {len(library)} passages, {limit} of them are read")
    print(f"Both halves are read, search only:       {before}")
    print(f"Both halves are read, with other halves: {now}")
    print(f"Passages added for each question:        {added / len(cuts):.2f}")
    print("Still missed:", *missed, sep="\n  ")
    return list(affected.values())


def measure_answers(
    model: LanguageModel, libraries: dict[str, Library], questions: Sequence[Question], target: Path
) -> None:
    llm = PacedModel(model, get_settings().evaluation_seconds_between_calls)
    method = method_of_app(get_settings())
    print(f"\n{len(questions)} questions, about {len(questions) * 6} calls to Gemini")
    results: dict[str, dict[str, Any]] = {}
    for question in questions:
        try:
            pair = {
                name: measure_answer(llm, library, question, method).model_dump(mode="json")
                for name, library in libraries.items()
            }
        except LlmUnavailable:
            print("\nGemini does not answer any more. The questions so far are saved.")
            break
        results[question.id] = pair
        print(f"\n{question.id}: {question.question}")
        for name, score in pair.items():
            print(f"  {name}: [{'; '.join(score['problems']) or 'ok'}] {flat(score['text'])}")
        _save(target, results)  # After every question, so nothing is paid twice.
    for name in libraries:
        right = sum(not pair[name]["problems"] for pair in results.values())
        print(f"Right with {name}: {right} of {len(results)}")
    print(f"Saved in {target}")


def _save(target: Path, results: dict[str, Any]) -> None:
    commit = ["git", "describe", "--always", "--dirty"]
    report = {
        "time": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": subprocess.run(commit, capture_output=True, text=True).stdout.strip(),  # noqa: S603
        "kind": "page_breaks",
        "settings": describe_settings(),
        "results": results,
    }
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", "utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--answers", action="store_true", help="also let the real Gemini answer")
    options = parser.parse_args()
    try:
        model = get_llm() if options.answers else None
    except AppError:
        sys.exit("No GEMINI_API_KEY in .env. It works without --answers.")
    documents, cuts = cut_documents()
    library = Library(documents)
    affected = measure_reading(library, cuts)
    if model:
        libraries = {"search only": SearchOnly(documents), "other halves": library}
        name = f"{datetime.now(UTC):%Y%m%d-%H%M%S}-page-breaks.json"
        measure_answers(model, libraries, affected, FOLDER / "results" / name)


if __name__ == "__main__":
    main()
