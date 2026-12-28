"""Checks with plain code whether a quote is really in a passage. No AI is involved."""

import re
import unicodedata

# The same character in different shapes. Language models often change these when they copy.
_SAME = str.maketrans(
    {
        **dict.fromkeys("“”„«»", '"'),
        **dict.fromkeys("‘’‚`´", "'"),
        **dict.fromkeys("‐‑‒–—−", "-"),
        "…": "...",
    }
)
# "is a" is in almost every text, so finding it proves nothing.
_MIN_LETTERS_AND_DIGITS = 8


def find_quote(passage: str, quote: str) -> str | None:
    """Return the quoted words as they are in the passage, or None if they are not there.

    Only spaces, line breaks, capital letters and the shape of quotes and dashes may differ.
    We return our own text, so even a tiny change by the model never reaches the student.
    """
    text, positions = _simplify(passage)
    wanted, _ = _simplify(unicodedata.normalize("NFC", quote))
    wanted = wanted.strip(" \"'.")
    if sum(character.isalnum() for character in wanted) < _MIN_LETTERS_AND_DIGITS:
        return None
    start = text.find(wanted)
    while start != -1:
        end = start + len(wanted)
        if _is_whole(text, start, end):
            original = passage[positions[start] : positions[end - 1] + 1]
            return " ".join(original.split())
        start = text.find(wanted, start + 1)
    return None


def _simplify(text: str) -> tuple[str, list[int]]:
    """Return the simplified text, and for each of its characters the original position."""
    characters: list[str] = []
    positions: list[int] = []
    for position, character in enumerate(text):
        if character.isspace():
            if characters and characters[-1] != " ":
                characters.append(" ")
                positions.append(position)
            continue
        for simple in character.translate(_SAME).casefold():
            characters.append(simple)
            positions.append(position)
    return "".join(characters), positions


def _is_whole(text: str, start: int, end: int) -> bool:
    """Refuse half words and half numbers: "40 percent" is not a quote of "140 percent"."""
    before, first = text[max(start - 2, 0) : start], text[start]
    last, after = text[end - 1], text[end : end + 2]
    if before and before[-1].isalnum() and first.isalnum():
        return False
    if after and after[0].isalnum() and last.isalnum():
        return False
    # "5 percent" is not a quote of "2.5 percent", "2-5 percent" or "-5 percent".
    if first.isdigit() and (before[-1:] == "-" or re.fullmatch(r"\d[.,]", before)):
        return False
    # "costs about 3" is not a quote of "costs about 3.5" or "costs about 3-4".
    return not (last.isdigit() and len(after) == 2 and after[0] in ".,-" and after[1].isdigit())
