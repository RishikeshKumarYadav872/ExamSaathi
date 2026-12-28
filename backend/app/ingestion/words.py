"""Splits text into words for keyword search.

Documents and questions must be split in the same way. We do not use PostgreSQL's own word
splitter: it reads "CS-204" as "cs" and the negative number "-204", and "TCP/IP" as a file
path. Students search for exactly such names.
"""

import re

# A number with its parts ("4.2.1"), or letters with an ending like in "C++" and "C#". So
# "CS204", "CS-204" and "cs 204" all become the same two words.
_WORD = re.compile(r"\d+(?:\.\d+)*|[^\W\d_]+(?:\+\+|#)?")
# An index entry has a maximum size. Without this, a "word" of thousands of letters in a
# strange PDF would make saving fail.
_MAX_LENGTH = 50

# Words of a question that say nothing about its topic. They are rare in lecture notes, so
# BM25 would think that they are important.
_IGNORED_TEXT = """
a an and are as at be been but by can could d did do does doesn don for from had has have how i if
in into is isn it its ll m may me might my of on or our re s shall should so t than that the their
them then there these they this those to us ve was we were what when where which while who whom
whose why will with would you your
"""
_IGNORED = frozenset(_IGNORED_TEXT.split())


def split_words(text: str) -> list[str]:
    """The words that matter for a search, in order and with repetitions."""
    found = (word.lower()[:_MAX_LENGTH] for word in _WORD.findall(text))
    return [_without_ending(word) for word in found if word not in _IGNORED]


def _without_ending(word: str) -> str:
    """ "queries" and "query" both become "queri": not pretty, but nobody sees it.

    This handles plurals only. Search by meaning takes care of the other forms.
    """
    if len(word) <= 3 or not word.isalpha():
        return word
    if word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    word = word.removesuffix("e")
    return f"{word[:-1]}i" if word.endswith("y") else word
