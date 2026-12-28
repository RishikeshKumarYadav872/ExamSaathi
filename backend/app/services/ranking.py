"""Puts search results in order. Only calculations, no database."""

import math
import uuid
from collections import Counter, defaultdict
from collections.abc import Sequence

from app.repositories.chunks import WordMatch

# The usual values. K1: how much a word that appears again still adds. B: how strongly long
# passages are held back, because they contain more words anyway.
K1 = 1.2
B = 0.75


def bm25(
    matches: Sequence[WordMatch], *, total_chunks: int, average_length: float
) -> dict[uuid.UUID, float]:
    """A score for every passage that contains a word of the question.

    `matches` must contain all passages with these words, because we count them here.
    """
    chunks_with_word = Counter(match.word for match in matches)
    scores: defaultdict[uuid.UUID, float] = defaultdict(float)
    for chunk_id, length, word, times in matches:
        found_in = chunks_with_word[word]
        rarity = math.log(1 + (total_chunks - found_in + 0.5) / (found_in + 0.5))
        long_passage = 1 - B + B * length / average_length
        scores[chunk_id] += rarity * times * (K1 + 1) / (times + K1 * long_passage)
    return dict(scores)


def best_first(scores: dict[uuid.UUID, float], limit: int) -> list[uuid.UUID]:
    # The ID breaks ties, so the same question always gives the same order.
    return sorted(scores, key=lambda chunk_id: (-scores[chunk_id], chunk_id))[:limit]


def fuse(rankings: Sequence[Sequence[uuid.UUID]], constant: int) -> list[uuid.UUID]:
    """Reciprocal Rank Fusion: combines several lists into one, best first.

    It uses only the position in each list. The scores themselves cannot be added: a
    similarity is at most 1, a BM25 score has no maximum.
    """
    scores: defaultdict[uuid.UUID, float] = defaultdict(float)
    for ranking in rankings:
        for position, chunk_id in enumerate(ranking, start=1):
            scores[chunk_id] += 1 / (constant + position)
    # Ties are common: first and third is worth as much as third and first. "sorted" keeps the
    # order in which we met them, so the first list decides. Give the better method first.
    return sorted(scores, key=lambda chunk_id: -scores[chunk_id])
