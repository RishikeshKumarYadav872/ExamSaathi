"""The questions and documents that we measure with. All were written for this project."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.services.answering import AnswerStatus
from app.services.understanding import ChatLine

FOLDER = Path(__file__).parents[2] / "evaluation"

# "development": seen while we chose settings. "test": only for the final numbers.
Split = Literal["development", "test"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(Strict):
    document: str
    page: int
    quote: str


class Question(Strict):
    id: str
    type: Literal[
        "one_chunk",
        "several_chunks",
        "several_documents",
        "conflict",
        "absent",
        "partial",
        "agreement",
        "follow_up",
        "malicious",
    ]
    split: Split
    history: list[ChatLine] = []
    question: str
    # A complete version of a follow-up question, for measuring search without a language model.
    standalone: str | None = None
    # For people. It can contain remarks.
    expected: str
    # Only the facts, for the judge. Without it, "expected" has no remarks and is used.
    reference: str | None = None
    status: AnswerStatus
    must_include: list[list[str]] = []
    must_not_include: list[str] = []
    evidence: list[Evidence]

    @property
    def full_question(self) -> str:
        return self.standalone or self.question

    @property
    def facts(self) -> str:
        return self.reference or self.expected


class Dataset(Strict):
    version: str
    note: str
    questions: list[Question]


@lru_cache
def load_dataset() -> Dataset:
    return Dataset.model_validate_json((FOLDER / "questions.json").read_text("utf-8"))


def load_documents() -> dict[str, list[str]]:
    """The pages of each document."""
    return {
        path.stem: path.read_text("utf-8").split("=== page ===\n")
        for path in sorted((FOLDER / "documents").glob("*.txt"))
    }
