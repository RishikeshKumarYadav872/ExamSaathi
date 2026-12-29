"""Things that many endpoints need, such as the logged-in user."""

from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import act_as, get_session
from app.core.errors import AppError
from app.core.rate_limit import RateLimit, enforce
from app.core.security import read_access_token
from app.models import User
from app.repositories import users

SessionDep = Annotated[Session, Depends(get_session)]

# Everything together. The page itself needs far less, but a script could keep the server busy.
# What costs money or a lot of work has its own, much stricter limit.
ALL_PER_USER = RateLimit("all-user", limit=600, window_seconds=60)

_bearer = HTTPBearer(auto_error=False, description="The access_token from /auth/login")


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    session: SessionDep,
) -> User:
    """The user comes only from the signed token, never from the URL or request body."""
    user_id = read_access_token(credentials.credentials) if credentials else None
    # Load the user every time, so blocking an account works at once.
    user = users.get(session, user_id) if user_id else None
    if user is None or not user.is_active:
        raise AppError(
            "NOT_AUTHENTICATED",
            "Please log in.",
            401,
            headers={"WWW-Authenticate": "Bearer"},
        )
    enforce(ALL_PER_USER, str(user.id), needed=False)
    # Gives the connection back. The endpoint may have to wait for a free thread, and the threads
    # may all be waiting for a connection. If we kept ours, both would wait for each other.
    session.commit()
    act_as(session, user.id)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_admin(user: CurrentUser) -> User:
    """The role comes from the database, not the token, so removing it works at once."""
    if user.role != "admin":
        raise AppError("FORBIDDEN", "You do not have permission to do this.", 403)
    return user


def check_origin(request: Request) -> None:
    """Protects endpoints that use the login cookie.

    Browsers attach cookies automatically, so another website could try to trigger these
    requests (CSRF). Browsers also say which site a request came from, and pages cannot
    fake that. SameSite cookies already block this; this is a second layer.
    """
    origin = request.headers.get("origin")
    if origin is None or origin in get_settings().allowed_origin_set:
        return  # No Origin header means that it is not a cross-site browser request.
    if urlsplit(origin).netloc == request.headers.get("host"):
        return  # The API's own page, such as /docs.
    raise AppError("ORIGIN_NOT_ALLOWED", "This request is not allowed from this website.", 403)
