"""The two places an answer can come from: the student's documents, or the web.

One answer always uses exactly one of them. The passages and citations have different types, so
a mixed list does not even pass the type check.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Literal, NamedTuple, Protocol

from app.repositories.chunks import PagePassage, SearchHit

AnswerMode = Literal["document_only", "document_web"]
SourceType = Literal["documents", "web"]

# Constants, never written by the model, so their wording cannot change.
NOT_FOUND_MESSAGE = (
    "Answer not found in your uploaded documents."
    " Try uploading a relevant document or enabling Web Search mode."
)
CONFLICT_MESSAGE = "Your documents do not agree about this."


class Passage(Protocol):
    @property
    def content(self) -> str: ...

    @property
    def name(self) -> str:
        """What the model and the student see as the origin."""

    @property
    def place(self) -> object:
        """Two passages from the same page have the same place."""


class Citation(NamedTuple):
    """Everything here comes from our database, nothing from the model."""

    document_id: uuid.UUID
    document_name: str
    page_number: int
    excerpt: str


class WebPassage(NamedTuple):
    url: str
    title: str
    site: str
    content: str

    @property
    def name(self) -> str:
        # Anybody can call a page "Wikipedia", so the address belongs to the name.
        return f"{self.title} ({self.site})"

    @property
    def place(self) -> str:
        return self.url


class WebCitation(NamedTuple):
    """Everything here comes from the search service, nothing from the model."""

    url: str
    title: str
    excerpt: str


@dataclass(frozen=True)
class Source[P: Passage, C]:
    type: SourceType
    cite: Callable[[P, str], C]
    # Words for the instructions of the language model.
    written_from: str
    checked_against: str
    place: str
    # Texts for the student.
    not_found: str
    conflict: str
    missing_part: str


DOCUMENTS = Source[SearchHit | PagePassage, Citation](
    type="documents",
    cite=lambda hit, excerpt: Citation(
        hit.document_id, hit.document_name, hit.page_number, excerpt
    ),
    written_from="the student's own documents",
    checked_against="a student's documents",
    place="document",
    not_found=NOT_FOUND_MESSAGE,
    conflict=CONFLICT_MESSAGE,
    missing_part="Not found in your documents",
)
# The student already chose the web mode, so there is no need to advertise it.
DOCUMENTS_BEFORE_WEB = replace(DOCUMENTS, not_found="Answer not found in your uploaded documents.")

WEB = Source[WebPassage, WebCitation](
    type="web",
    cite=lambda passage, excerpt: WebCitation(passage.url, passage.title, excerpt),
    written_from="web pages",
    checked_against="web pages",
    place="web page",
    not_found="No reliable answer found on the web.",
    conflict="These web pages do not agree about this.",
    missing_part="Not found on the web",
)
