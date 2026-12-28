"""Tries to forge tokens in the ways an attacker would."""

import base64
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest

from app.core import security
from app.core.config import get_settings

USER_ID = uuid.uuid4()


def _claims(**changes: Any) -> dict[str, Any]:
    now = datetime.now(UTC)
    claims = {
        "sub": str(USER_ID),
        "iat": now,
        "exp": now + timedelta(minutes=5),
        "iss": security.ISSUER,
        "aud": security.AUDIENCE,
    }
    claims.update(changes)
    return {name: value for name, value in claims.items() if value is not None}


def _sign(claims: dict[str, Any], secret: str | None = None, algorithm: str = "HS256") -> str:
    key = secret or get_settings().jwt_secret.get_secret_value()
    return jwt.encode(claims, key, algorithm=algorithm)


def test_password_is_stored_as_a_salted_argon2id_hash() -> None:
    first = security.hash_password("correct horse")
    second = security.hash_password("correct horse")
    assert first.startswith("$argon2id$")
    assert first != second  # Random salt: equal passwords do not look equal.
    assert security.verify_password("correct horse", first)
    assert not security.verify_password("wrong horse", first)


def test_unknown_user_or_broken_hash_never_passes() -> None:
    assert not security.verify_password("anything", None)
    assert not security.verify_password("anything", "not-a-hash")


def test_unknown_user_costs_the_same_work(monkeypatch: pytest.MonkeyPatch) -> None:
    """Checks that a hash is really computed, without unreliable time measurements."""
    calls: list[str] = []

    class SpyHasher:
        def verify(self, password_hash: str, password: str) -> bool:
            calls.append(password_hash)
            return True

    monkeypatch.setattr(security, "_hasher", SpyHasher())
    assert security.verify_password("anything", None) is False
    assert calls == [security._DUMMY_HASH]


def test_own_token_is_accepted_and_holds_no_private_data() -> None:
    token = security.create_access_token(USER_ID)
    assert security.read_access_token(token) == USER_ID
    claims = jwt.decode(token, options={"verify_signature": False})
    assert set(claims) == {"sub", "iat", "exp", "iss", "aud"}


def test_helper_builds_valid_tokens() -> None:
    """Without this, the rejection tests below could pass for the wrong reason."""
    assert security.read_access_token(_sign(_claims())) == USER_ID


@pytest.mark.parametrize(
    "changes",
    [
        {"exp": datetime.now(UTC) - timedelta(seconds=1)},
        {"exp": None},
        {"sub": None},
        {"sub": "not-a-uuid"},
        {"iss": "someone-else"},
        {"aud": "another-api"},
        {"aud": None},
    ],
    ids=["expired", "no-expiry", "no-user", "bad-user", "issuer", "audience", "no-audience"],
)
def test_token_with_wrong_claims_is_rejected(changes: dict[str, Any]) -> None:
    assert security.read_access_token(_sign(_claims(**changes))) is None


def test_token_signed_with_another_secret_is_rejected() -> None:
    assert security.read_access_token(_sign(_claims(), secret="x" * 40)) is None


def test_token_with_another_algorithm_is_rejected() -> None:
    secret = "y" * 64
    assert security.read_access_token(_sign(_claims(), algorithm="HS512", secret=secret)) is None
    assert security.read_access_token(jwt.encode(_claims(), "", algorithm="none")) is None


def test_changing_the_user_inside_a_token_is_detected() -> None:
    header, payload, signature = _sign(_claims()).split(".")
    claims = json.loads(base64.urlsafe_b64decode(payload + "=="))
    claims["sub"] = str(uuid.uuid4())
    forged = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    assert security.read_access_token(f"{header}.{forged}.{signature}") is None


@pytest.mark.parametrize("token", ["", "abc", "a.b.c"])
def test_garbage_is_rejected(token: str) -> None:
    assert security.read_access_token(token) is None
