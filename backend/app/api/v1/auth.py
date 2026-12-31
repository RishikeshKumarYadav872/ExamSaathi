"""Register, log in, refresh and log out."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response

from app.api.deps import CurrentUser, SessionDep, check_origin
from app.api.routing import ReleasingRoute
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.rate_limit import RateLimit, enforce
from app.models import User
from app.schemas.auth import (
    ChangePasswordRequest,
    DeleteAccountRequest,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
)
from app.schemas.users import UserResponse
from app.services import auth, users

router = APIRouter(prefix="/auth", tags=["auth"], route_class=ReleasingRoute)

COOKIE_NAME = "refresh_token"
# The browser sends the cookie only to these endpoints, not with every request.
COOKIE_PATH = "/api/v1/auth"

QUARTER_HOUR = 15 * 60
# Many students can share one college IP address, so the limits per IP are generous and
# the strict limit is per IP and account together.
REGISTER_PER_IP = RateLimit("register-ip", limit=50, window_seconds=60 * 60)
LOGIN_PER_IP = RateLimit("login-ip", limit=200, window_seconds=QUARTER_HOUR)
LOGIN_PER_IP_AND_EMAIL = RateLimit("login-ip-email", limit=10, window_seconds=QUARTER_HOUR)
# Stops guessing one account from many addresses.
LOGIN_PER_EMAIL = RateLimit("login-email", limit=50, window_seconds=QUARTER_HOUR)
# Somebody at an unlocked computer must not be able to guess the password there.
PASSWORD_PER_USER = RateLimit("password-user", limit=10, window_seconds=QUARTER_HOUR)
REFRESH_PER_IP = RateLimit("refresh-ip", limit=600, window_seconds=QUARTER_HOUR)

RefreshCookie = Annotated[str | None, Cookie(alias=COOKIE_NAME)]


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _token_response(response: Response, tokens: auth.Tokens) -> TokenResponse:
    settings = get_settings()
    response.set_cookie(
        COOKIE_NAME,
        tokens.refresh_token,
        max_age=max(int((tokens.refresh_expires_at - datetime.now(UTC)).total_seconds()), 0),
        path=COOKIE_PATH,
        httponly=True,  # JavaScript cannot read it, so a script attack cannot steal it.
        secure=settings.is_production,  # HTTPS only. Local development uses plain HTTP.
        samesite="strict",  # Not sent with requests that other websites start.
    )
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(
        access_token=tokens.access_token,
        expires_in=int(settings.access_token_lifetime.total_seconds()),
    )


@router.post("/register", status_code=201, response_model=UserResponse, summary="Create an account")
def register(body: RegisterRequest, request: Request, session: SessionDep) -> User:
    enforce(REGISTER_PER_IP, _client_ip(request))
    return auth.register(
        session,
        email=body.email,
        password=body.password.get_secret_value(),
        full_name=body.full_name,
    )


@router.post("/login", summary="Log in")
def login(
    body: LoginRequest, request: Request, response: Response, session: SessionDep
) -> TokenResponse:
    """Returns an access token and sets the refresh token as a cookie."""
    ip = _client_ip(request)
    enforce(LOGIN_PER_IP, ip)
    enforce(LOGIN_PER_IP_AND_EMAIL, f"{ip}|{body.email}")
    enforce(LOGIN_PER_EMAIL, body.email)
    tokens = auth.login(session, email=body.email, password=body.password.get_secret_value())
    return _token_response(response, tokens)


@router.post("/refresh", dependencies=[Depends(check_origin)], summary="Get a new access token")
def refresh(
    request: Request, response: Response, session: SessionDep, refresh_token: RefreshCookie = None
) -> TokenResponse:
    """Uses the cookie from login. Each cookie works once and is replaced."""
    enforce(REFRESH_PER_IP, _client_ip(request))
    if refresh_token is None:
        raise AppError("SESSION_EXPIRED", "Your session has ended. Please log in again.", 401)
    return _token_response(response, auth.refresh(session, refresh_token))


@router.post("/password", summary="Change your password")
def change_password(
    body: ChangePasswordRequest, user: CurrentUser, response: Response, session: SessionDep
) -> TokenResponse:
    """Ends all logins of this account, and gives this browser a new one."""
    enforce(PASSWORD_PER_USER, str(user.id))
    tokens = auth.change_password(
        session,
        user,
        current=body.current_password.get_secret_value(),
        new=body.new_password.get_secret_value(),
    )
    return _token_response(response, tokens)


@router.post("/logout", status_code=204, dependencies=[Depends(check_origin)], summary="Log out")
def logout(response: Response, session: SessionDep, refresh_token: RefreshCookie = None) -> None:
    """Ends this login. An access token already given out works until it expires."""
    if refresh_token is not None:
        auth.logout(session, refresh_token)
    _forget_cookie(response)


@router.post("/delete-account", status_code=204, summary="Delete your account and all your data")
def delete_account(body: DeleteAccountRequest, user: CurrentUser, response: Response) -> None:
    """Needs the password again: somebody else may sit at an unlocked computer."""
    enforce(PASSWORD_PER_USER, str(user.id))
    users.delete_account(user.id, body.password.get_secret_value())
    _forget_cookie(response)


def _forget_cookie(response: Response) -> None:
    response.delete_cookie(
        COOKIE_NAME,
        path=COOKIE_PATH,
        httponly=True,
        secure=get_settings().is_production,
        samesite="strict",
    )
