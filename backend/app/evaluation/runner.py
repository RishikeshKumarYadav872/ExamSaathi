"""Measures one question. The app's worker and scripts/evaluate.py both use this."""

import time
from typing import Any

from app.core.config import get_settings
from app.evaluation.dataset import Question, load_dataset
from app.evaluation.judge import judge
from app.evaluation.library import Library, Method, rerank_candidates
from app.evaluation.measures import (
    DEPTH,
    METHODS,
    AnswerScore,
    JudgeScores,
    SearchScores,
    check_answer,
    score_search,
)
from app.providers import embeddings, reranker
from app.providers.llm import LanguageModel, LlmReply
from app.services.answering import write_answer
from app.services.model_calls import Usage
from app.services.sources import DOCUMENTS
from app.services.steps import run
from app.services.understanding import understand


class PacedModel:
    """Leaves time between calls, because free keys allow only a few of them per minute."""

    def __init__(self, llm: LanguageModel, seconds: float) -> None:
        self._llm = llm
        self._seconds = seconds
        self._last_call = -seconds
        # This waiting is not the fault of the app, so it must not count as response time.
        self.waited = 0.0

    def generate_json(self, *, instructions: str, data: str, schema: dict[str, Any]) -> LlmReply:
        pause = self._last_call + self._seconds - time.monotonic()
        if pause > 0:
            time.sleep(pause)
            self.waited += pause
        try:
            return self._llm.generate_json(instructions=instructions, data=data, schema=schema)
        finally:
            self._last_call = time.monotonic()


def describe_settings() -> dict[str, Any]:
    """Everything that can change a result. Two runs are comparable only if this is equal."""
    settings = get_settings()
    return {
        "dataset": load_dataset().version,
        "embedding_model": embeddings.MODEL_NAME,
        "reranking_model": reranker.MODEL_NAME,
        "language_model": settings.gemini_model,
        "judge_model": settings.evaluation_judge_model or settings.gemini_model,
        "chunk_tokens": settings.chunk_tokens,
        "chunk_overlap_tokens": settings.chunk_overlap_tokens,
        "search_candidates": settings.search_candidates,
        "rrf_constant": settings.rrf_constant,
        "rerank_candidates": rerank_candidates(settings),
        "answer_passages": settings.answer_passages,
    }


def measure_search(library: Library, question: Question) -> SearchScores:
    scores: SearchScores = {}
    for method in METHODS:
        started = time.perf_counter()
        passages = library.search(question.full_question, DEPTH, method)
        milliseconds = (time.perf_counter() - started) * 1000
        scores[method] = score_search(question.evidence, passages, milliseconds)
    return scores


def measure_answer(
    llm: PacedModel, library: Library, question: Question, method: Method
) -> AnswerScore:
    """Raises LlmUnavailable."""
    usage = Usage()
    started, waited = time.monotonic(), llm.waited
    understood = understand(llm, usage, question.question, question.history)
    limit = get_settings().answer_passages
    passages = library.search_whole_sentences(understood.question, limit, method)
    answer = run(write_answer(llm, usage, understood, passages, DOCUMENTS))
    seconds = time.monotonic() - started - (llm.waited - waited)
    return AnswerScore(
        understood_as=understood.question,
        status=answer.status,
        text=answer.text,
        citations=[f"{c.document_name}, page {c.page_number}" for c in answer.citations],
        problems=check_answer(question, answer.status, answer.text),
        milliseconds=seconds * 1000,
        model=usage.model,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
    )


def judge_answer(
    llm: LanguageModel, library: Library, question: Question, answer: AnswerScore, method: Method
) -> JudgeScores:
    # The same search again gives the same passages, so we do not need to store them.
    limit = get_settings().answer_passages
    passages = library.search_whole_sentences(answer.understood_as, limit, method)
    return judge(llm, question, answer, [passage.content for passage in passages])


def warm_up() -> None:
    """Loading the models must not count as search time."""
    embeddings.load()
    reranker.score("warm up", ["warm up"])
