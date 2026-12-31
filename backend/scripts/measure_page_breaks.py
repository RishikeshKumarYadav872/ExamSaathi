"""Does Gemini get to read both halves of a sentence that continues on the next page?

    uv run python scripts/measure_page_breaks.py

Free, and stays on your PC. No sentence of our sample documents crosses a page. So this makes
the hard case: it starts a new page in the middle of sentences that answer our questions.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.evaluation.dataset import load_dataset, load_documents  # noqa: E402
from app.evaluation.library import Library  # noqa: E402


def flat(text: str) -> str:
    return " ".join(text.split())


def main() -> None:
    documents = {name: [flat(page) for page in pages] for name, pages in load_documents().items()}
    cases = []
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
            cases.append((question.full_question, evidence.document, left, right))

    library = Library(documents)
    limit = get_settings().answer_passages
    halves, whole, added = 0, 0, 0
    missed = []
    for question_text, document, left, right in cases:
        hits = library.search(question_text, limit)
        passages = library.search_whole_sentences(question_text, limit)

        def has_both(found: list, document: str = document, a: str = left, b: str = right) -> bool:
            texts = [flat(p.content) for p in found if p.document_name == document]
            return any(t.endswith(a) for t in texts) and any(t.startswith(b) for t in texts)

        halves += has_both(hits)
        added += len(passages) - len(hits)
        if has_both(passages):
            whole += 1
        else:
            missed.append(f"{left} | {right}")
    print(f"{len(cases)} cut sentences, {len(library)} passages, {limit} of them are read")
    print(f"Both halves are read, search only:       {halves}")
    print(f"Both halves are read, with other halves: {whole}")
    print(f"Passages added for each question:        {added / len(cases):.2f}")
    print("Still missed:", *missed, sep="\n  ")


if __name__ == "__main__":
    main()
