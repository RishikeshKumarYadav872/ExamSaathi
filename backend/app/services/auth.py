"""Rules for accounts and sessions.

How a session works:
- Login gives a short access token (15 minutes) and a long refresh token (14 days).
- Each refresh token works once. Using it gives a new one ("rotation").
- If a used token appears again later, someone may have copied it. We then end that
  whole login, for the thief and the student, and the student logs in again.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import get_settings
from app.core.errors import AppError
from app.models import RefreshToken, User
from app.repositories import refresh_tokens, users

logger = structlog.get_logger()

# Two browser tabs can refresh at the same moment with the same cookie. The second one
# gets an error, but that is not theft. It receives no token, so waiting costs no safety.
REUSE_GRACE = timedelta(seconds=10)


@dataclass(frozen=True)
class Tokens:
    access_token: str
    refresh_token: str
    refresh_expires_at: datetime


def register(session: Session, *, email: str, password: str, full_name: str) -> User:
    user = User(email=email, password_hash=security.hash_password(password), full_name=full_name)
    session.add(user)
    try:
        # We do not check first whether the email exists. Two requests could both pass
        # that check. Only the database's unique rule is always right.
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        diagnostics = getattr(exc.orig, "diag", None)
        if getattr(diagnostics, "constraint_name", None) == "uq_users_email":
            raise AppError(
                "EMAIL_ALREADY_REGISTERED", "An account with this email already exists.", 409
            ) from exc
        raise
    logger.info("user_registered", user_id=str(user.id))
    return user


def login(session: Session, *, email: str, password: str) -> Tokens:
    user = users.get_by_email(session, email)
    password_ok = security.verify_password(password, user.password_hash if user else None)
    if user is None or not password_ok or not user.is_active:
        logger.info("login_failed")
        # The same message for every reason, so it does not reveal which emails exist.
        raise AppError("INVALID_CREDENTIALS", "Email or password is incorrect.", 401)

    if security.needs_rehash(user.password_hash):
        user.password_hash = security.hash_password(password)

    now = datetime.now(UTC)
    refresh_tokens.delete_expired(session, user.id, now)
    tokens = _issue(session, user.id, uuid.uuid4(), now + get_settings().refresh_token_lifetime)
    session.commit()
    logger.info("login_succeeded", user_id=str(user.id))
    return tokens


def refresh(session: Session, raw_token: str) -> Tokens:
    token_hash = security.hash_refresh_token(raw_token)
    found = refresh_tokens.get_by_hash(session, token_hash)
    if found is None:
        raise _session_expired()

    # Handle one refresh per user at a time. Then read the token again, because another
    # request may have used it while we were waiting for the lock.
    user = users.get_locked(session, found.user_id)
    token = refresh_tokens.get_by_hash(session, token_hash)
    if user is None or token is None:
        raise _session_expired()

    now = datetime.now(UTC)
    if token.revoked_at is not None:
        if now - token.revoked_at > REUSE_GRACE:
            refresh_tokens.revoke_family(session, token.family_id, now)
            session.commit()
            logger.warning("refresh_token_reused", user_id=str(user.id))
        raise _session_expired()
    if token.expires_at <= now or not user.is_active:
        raise _session_expired()

    token.revoked_at = now
    # Keep the first expiry date. Otherwise a stolen session could be extended forever.
    tokens = _issue(session, user.id, token.family_id, token.expires_at)
    session.commit()
    return tokens


def logout(session: Session, raw_token: str) -> None:
    found = refresh_tokens.get_by_hash(session, security.hash_refresh_token(raw_token))
    if found is None:
        return  # Already logged out. Nothing to do.
    users.get_locked(session, found.user_id)  # Wait for a refresh that is in progress.
    refresh_tokens.revoke_family(session, found.family_id, datetime.now(UTC))
    session.commit()


def _issue(
    session: Session, user_id: uuid.UUID, family_id: uuid.UUID, expires_at: datetime
) -> Tokens:
    raw_token = security.new_refresh_token()
    session.add(
        RefreshToken(
            user_id=user_id,
            family_id=family_id,
            token_hash=security.hash_refresh_token(raw_token),
            expires_at=expires_at,
        )
    )
    return Tokens(security.create_access_token(user_id), raw_token, expires_at)


def _session_expired() -> AppError:
    return AppError("SESSION_EXPIRED", "Your session has ended. Please log in again.", 401)
