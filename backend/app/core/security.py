"""Passwords and tokens. Uses well-known libraries; no home-made cryptography."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime
from threading import BoundedSemaphore

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

ALGORITHM = "HS256"
ISSUER = "examsaathi"
AUDIENCE = "examsaathi-api"

_hasher = PasswordHasher()  # Argon2id with the library's recommended cost.
# Each hash uses about 64 MB of memory on purpose. Without a limit, many logins at the
# same moment could use up all the memory of a small server.
_hash_slots = BoundedSemaphore(4)
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    with _hash_slots:
        return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Check a password. Pass None as the hash when the user does not exist.

    We then check against a dummy hash, so the answer takes equally long. A faster
    answer would tell an attacker which emails are registered.
    """
    try:
        with _hash_slots:
            _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def needs_rehash(password_hash: str) -> bool:
    """True when the hash was made with older, weaker settings."""
    return _hasher.check_needs_rehash(password_hash)


def create_access_token(user_id: uuid.UUID) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    # Only the user ID. A JWT is signed, not encrypted: anyone can read what is inside.
    claims = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + settings.access_token_lifetime,
        "iss": ISSUER,
        "aud": AUDIENCE,
    }
    return jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm=ALGORITHM)


def read_access_token(token: str) -> uuid.UUID | None:
    """Return the user ID, or None if anything about the token is wrong."""
    try:
        claims = jwt.decode(
            token,
            get_settings().jwt_secret.get_secret_value(),
            # Fixed here. Never trust the algorithm written inside the token: an attacker
            # could write "none" and skip the signature.
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": ["sub", "iat", "exp", "iss", "aud"]},
        )
        return uuid.UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        return None


def new_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    # A fast hash is fine here: unlike a password, the token is 256 random bits, so
    # guessing it is impossible.
    return hashlib.sha256(token.encode()).hexdigest()
