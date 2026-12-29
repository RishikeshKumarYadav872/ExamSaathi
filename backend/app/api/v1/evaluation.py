"""Measures how good search and answers are. Only for admins."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app.api.deps import SessionDep, require_admin
from app.api.routing import ReleasingRoute
from app.core.config import get_settings
from app.evaluation.dataset import load_dataset
from app.models import EvaluationRun
from app.providers.llm import get_llm
from app.repositories import evaluation as runs
from app.schemas.evaluation import (
    QuestionResult,
    RunDetailResponse,
    RunListResponse,
    RunRequest,
    RunResponse,
)
from app.services import evaluation

# For the whole router, so that a new endpoint cannot forget it.
router = APIRouter(
    prefix="/evaluation",
    tags=["evaluation"],
    dependencies=[Depends(require_admin)],
    route_class=ReleasingRoute,
)


@router.post("/run", status_code=202, response_model=RunResponse, summary="Start a measurement")
def start(body: RunRequest, session: SessionDep) -> EvaluationRun:
    """The work happens in the background. Ask `GET /evaluation/results/{id}` for the result."""
    if body.kind == "search":
        return evaluation.create(session, "search", method=None, with_judge=False)
    get_llm()  # Fails at once if there is no key, instead of later in the worker.
    return evaluation.create(session, "answers", method=body.method, with_judge=body.judge)


@router.get("/results", summary="List the newest measurements")
def list_results(
    session: SessionDep, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> RunListResponse:
    return RunListResponse(
        items=[RunResponse.model_validate(run) for run in runs.list_newest(session, limit)],
        can_measure_answers=bool(get_settings().gemini_api_key.get_secret_value()),
    )


@router.get("/results/{run_id}", summary="Show one measurement with every question")
def get_result(run_id: uuid.UUID, session: SessionDep) -> RunDetailResponse:
    run = evaluation.get(session, run_id)
    scores: dict[str, dict[str, Any]] = runs.load_scores(session, run_id)
    field = "search" if run.kind == "search" else "answer"
    results = [
        QuestionResult.model_validate(
            {
                "id": q.id,
                "type": q.type,
                "split": q.split,
                "question": q.question,
                "expected": q.expected,
                field: scores[q.id],
            }
        )
        for q in load_dataset().questions
        if q.id in scores
    ]
    return RunDetailResponse(**RunResponse.model_validate(run).model_dump(), results=results)


@router.post(
    "/results/{run_id}/continue",
    status_code=202,
    response_model=RunResponse,
    summary="Continue a measurement that stopped",
)
def resume(run_id: uuid.UUID, session: SessionDep) -> EvaluationRun:
    if evaluation.get(session, run_id).kind == "answers":
        get_llm()
    return evaluation.resume(session, run_id)
