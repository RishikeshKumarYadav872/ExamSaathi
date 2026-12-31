"""Summaries, quizzes, flashcards and comparisons, made only from your documents."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import CurrentUser, SessionDep
from app.api.routing import ReleasingRoute
from app.core.rate_limit import RateLimit, enforce
from app.models import StudyMaterial, User
from app.providers.llm import get_llm
from app.schemas.learning import (
    CompareRequest,
    FlashcardsRequest,
    MaterialDetailResponse,
    MaterialListResponse,
    MaterialResponse,
    MaterialSection,
    QuizRequest,
    SummaryRequest,
)
from app.services import study
from app.services.study_content import read_content
from app.services.study_plan import Plan

router = APIRouter(prefix="/learning", tags=["learning"], route_class=ReleasingRoute)

# One request can cost 50 calls to the language model.
STUDY_PER_MINUTE = RateLimit("study-minute", limit=5, window_seconds=60)
STUDY_PER_DAY = RateLimit("study-day", limit=20, window_seconds=24 * 60 * 60)

# Fails at once if there is no key, instead of later in the worker.
NEEDS_LLM = [Depends(get_llm)]


def _limit(user: User) -> None:
    enforce(STUDY_PER_MINUTE, str(user.id))
    enforce(STUDY_PER_DAY, str(user.id))


@router.post(
    "/summary",
    status_code=202,
    response_model=MaterialResponse,
    dependencies=NEEDS_LLM,
    summary="Summarize a document or write revision notes",
)
def summarize(body: SummaryRequest, user: CurrentUser, session: SessionDep) -> StudyMaterial:
    """The work happens in the background. Ask `GET /learning/{id}` until it is `completed`."""
    _limit(user)
    return study.create(session, user.id, body.style, [body.document_id], pages=body.pages)


@router.post(
    "/quiz",
    status_code=202,
    response_model=MaterialResponse,
    dependencies=NEEDS_LLM,
    summary="Make a quiz or exam questions",
)
def make_quiz(body: QuizRequest, user: CurrentUser, session: SessionDep) -> StudyMaterial:
    """Reads parts from all over the document. Another quiz usually reads other parts."""
    _limit(user)
    return study.create(
        session, user.id, body.type, [body.document_id], pages=body.pages, question_count=body.count
    )


@router.post(
    "/flashcards",
    status_code=202,
    response_model=MaterialResponse,
    dependencies=NEEDS_LLM,
    summary="Make flashcards",
)
def make_flashcards(
    body: FlashcardsRequest, user: CurrentUser, session: SessionDep
) -> StudyMaterial:
    _limit(user)
    return study.create(
        session,
        user.id,
        "flashcards",
        [body.document_id],
        pages=body.pages,
        question_count=body.count,
    )


@router.post(
    "/compare",
    status_code=202,
    response_model=MaterialResponse,
    dependencies=NEEDS_LLM,
    summary="Compare what documents say about a topic",
)
def compare(body: CompareRequest, user: CurrentUser, session: SessionDep) -> StudyMaterial:
    """Looks up the topic in each document. It does not compare the documents as a whole."""
    _limit(user)
    return study.create(session, user.id, "comparison", body.document_ids, topic=body.topic)


@router.get("", summary="List your study material, newest first")
def list_materials(
    user: CurrentUser,
    session: SessionDep,
    document_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> MaterialListResponse:
    items, total = study.list_page(
        session, user.id, document_id=document_id, limit=limit, offset=offset
    )
    return MaterialListResponse(
        items=[MaterialResponse.model_validate(item) for item in items], total=total
    )


@router.get("/{material_id}", summary="Status and content of one material")
def get_material(
    material_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> MaterialDetailResponse:
    material = study.get(session, user.id, material_id)
    items = study.list_items(session, material)
    contents: dict[int, list[object]] = {}
    for item in items:
        contents.setdefault(item.section, []).append(read_content.validate_python(item.content))
    planned = Plan.model_validate(material.plan).sections if items and material.plan else []
    sections = [
        MaterialSection(**section.model_dump(), items=contents.get(number, []))
        for number, section in enumerate(planned)
    ]
    if items and not planned:  # A comparison.
        sections = [MaterialSection(title=None, first_page=None, last_page=None, items=contents[0])]
    return MaterialDetailResponse(
        **MaterialResponse.model_validate(material).model_dump(
            exclude={"error_message", "continues_at"}
        ),
        next_check_at=material.next_check_at,
        sections=sections,
    )


@router.post(
    "/{material_id}/retry",
    status_code=202,
    response_model=MaterialResponse,
    dependencies=NEEDS_LLM,
    summary="Continue failed material",
)
def retry_material(material_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> StudyMaterial:
    _limit(user)
    return study.retry(session, user.id, material_id)


@router.delete("/{material_id}", status_code=204, summary="Delete material, or stop making it")
def delete_material(material_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    study.delete(session, user.id, material_id)
