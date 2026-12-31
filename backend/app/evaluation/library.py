"""All sample documents in memory, searched in the same way as in the app.

It cleans, splits, embeds and ranks with the app's own code, and only compares vectors and
counts words here instead of in PostgreSQL. So nobody has to upload the documents first, and
they never appear between the documents of a student.
"""

import statistics
import uuid
from collections import Counter
from functools import lru_cache
from typing import Literal

import numpy as np

from app.core.config import Settings, get_settings
from app.evaluation.dataset import load_documents
from app.ingestion.clean import clean_pages
from app.ingestion.words import split_words
from app.providers import embeddings
from app.repositories.chunks import PagePassage, SearchHit, WordMatch
from app.services.page_breaks import add_other_halves, neighbours
from app.services.ranking import best_first, bm25, fuse
from app.services.search import rerank

# "+": with the reranker.
Method = Literal["vector", "keywords", "hybrid", "vector+", "hybrid+"]


class Library:
    def __init__(self, documents: dict[str, list[str]]) -> None:
        # Loads LangChain, which is slow. The API imports this file, but never builds a library.
        from app.ingestion.chunk import split_pages

        self._chunks = [
            (name, chunk)
            for name, pages in documents.items()
            for chunk in split_pages(clean_pages(pages))
        ]
        self._vectors = embeddings.embed_passages([chunk.content for _, chunk in self._chunks])
        self._words = [Counter(split_words(chunk.content)) for _, chunk in self._chunks]
        self._lengths = [chunk.token_count for _, chunk in self._chunks]
        # Always the same IDs, so ties always end in the same way.
        self._ids = [uuid.uuid5(uuid.NAMESPACE_URL, str(i)) for i in range(len(self._chunks))]

    def __len__(self) -> int:
        return len(self._chunks)

    def search(self, question: str, limit: int, method: Method | None = None) -> list[SearchHit]:
        """Without a method: the one that the app uses."""
        settings = get_settings()
        if method is None:
            method = method_of_app(settings)
        # The vectors have length 1, so this product is the cosine similarity.
        similarity = self._vectors @ embeddings.embed_query(question)
        rankings = []
        if method != "keywords":
            closest = np.argsort(-similarity, kind="stable")[: settings.search_candidates]
            rankings.append([self._ids[i] for i in closest])
        if method in ("keywords", "hybrid", "hybrid+"):
            scores = bm25(
                self._count_words(question),
                total_chunks=len(self),
                average_length=statistics.mean(self._lengths),
            )
            rankings.append(best_first(scores, settings.search_candidates))
        candidates = rerank_candidates(settings) if method.endswith("+") else 0
        order = fuse(rankings, settings.rrf_constant)[: max(limit, candidates)]
        chosen = [self._ids.index(id_) for id_ in order]
        hits = [self._hit(i, float(similarity[i])) for i in chosen]
        return (rerank(question, hits, candidates) if candidates else hits)[:limit]

    def search_whole_sentences(
        self, question: str, limit: int, method: Method | None = None
    ) -> list[SearchHit | PagePassage]:
        """What Gemini reads, as in the app."""
        hits = self.search(question, limit, method)
        places = {(hit.document_id, hit.chunk_index): hit for hit in self.everything()}
        around = {
            place: PagePassage(*places[place][:4]) for place in neighbours(hits) if place in places
        }
        return add_other_halves(hits, around)

    def everything(self) -> list[SearchHit]:
        return [self._hit(i, 0) for i in range(len(self))]

    def _hit(self, index: int, similarity: float) -> SearchHit:
        name, chunk = self._chunks[index]
        document_id = uuid.uuid5(uuid.NAMESPACE_URL, name)
        # Positions in the whole library. The passages of a document are next to each other.
        return SearchHit(document_id, name, chunk.page_number, chunk.content, similarity, index)

    def _count_words(self, question: str) -> list[WordMatch]:
        return [
            WordMatch(id_, length, word, words[word])
            for id_, length, words in zip(self._ids, self._lengths, self._words, strict=True)
            for word in set(split_words(question))
            if word in words
        ]


def method_of_app(settings: Settings) -> Method:
    if settings.rerank_candidates:
        return "hybrid+" if settings.keyword_search else "vector+"
    return "hybrid" if settings.keyword_search else "vector"


def rerank_candidates(settings: Settings) -> int:
    """If the app does not rerank, we can still measure what it would bring."""
    default: int = Settings.model_fields["rerank_candidates"].default
    return settings.rerank_candidates or default


@lru_cache(maxsize=1)
def get_library() -> Library:
    """Preparing it takes some seconds, so a worker does it only once."""
    return Library(load_documents())
