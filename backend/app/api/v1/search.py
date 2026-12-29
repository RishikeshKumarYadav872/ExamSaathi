"""Search your own documents by meaning and by words."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, SessionDep
from app.api.routing import ReleasingRoute
from app.core.rate_limit import RateLimit, enforce
from app.schemas.search import SearchRequest, SearchResponse, SearchResult
from app.services import search as search_service

router = APIRouter(prefix="/search", tags=["search"], route_class=ReleasingRoute)

SEARCH_PER_USER = RateLimit("search-user", limit=60, window_seconds=60)


# POST, not GET: a question in the address would end up in logs and browser history.
@router.post("", summary="Find the passages that fit a question best")
def search(body: SearchRequest, user: CurrentUser, session: SessionDep) -> SearchResponse:
    """Combines search by meaning with keyword search. Always returns the best passages, even
    if none of them answers the question."""
    enforce(SEARCH_PER_USER, str(user.id))
    hits = search_service.search(
        session, user.id, body.question, document_ids=body.document_ids, limit=body.limit
    )
    return SearchResponse(items=[SearchResult.model_validate(hit) for hit in hits])
