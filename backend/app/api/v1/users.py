"""The logged-in user's own profile."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, SessionDep
from app.api.routing import ReleasingRoute
from app.models import User
from app.schemas.users import UpdateProfileRequest, UserResponse
from app.services import users

# There is no /users/{id}. If the URL has no ID, nobody can try another person's ID.
router = APIRouter(prefix="/users", tags=["users"], route_class=ReleasingRoute)


@router.get("/me", response_model=UserResponse, summary="View your profile")
def get_me(user: CurrentUser) -> User:
    return user


@router.patch("/me", response_model=UserResponse, summary="Change your profile")
def update_me(body: UpdateProfileRequest, user: CurrentUser, session: SessionDep) -> User:
    return users.update_profile(session, user, body.model_dump(exclude_unset=True))
