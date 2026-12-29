"""The whole login system against real PostgreSQL and Redis."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from typing import Any

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import deps
from app.api.deps import require_admin
from app.core import security
from app.core.config import get_settings
from app.core.database import get_engine
from app.core.errors import AppError
from app.core.rate_limit import RateLimit
from app.core.security import needs_rehash
from app.main import create_app
from app.models import RefreshToken, User
from app.repositories import refresh_tokens
from app.services import auth
from tests.integration.conftest import PASSWORD, bearer, login, register

pytestmark = pytest.mark.integration

ME = "/api/v1/users/me"


def _cookie(client: TestClient) -> str:
    value = client.cookies.get("refresh_token")
    assert value
    return str(value)


def _refresh_with(client: TestClient, token: str) -> int:
    """Send one specific refresh token, as a thief with a copy would."""
    client.cookies.clear()
    headers = {"Cookie": f"refresh_token={token}"}
    return int(client.post("/api/v1/auth/refresh", headers=headers).status_code)


def _make_revoked_tokens_older(session: Session) -> None:
    """Move past the 10 second grace period without waiting for it."""
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.revoked_at.is_not(None))
        .values(revoked_at=RefreshToken.revoked_at - timedelta(minutes=1))
    )
    session.commit()


# --- Registration ---


def test_register_login_and_view_profile(client: TestClient) -> None:
    created = register(client, "Asha@Example.com")
    assert created["email"] == "asha@example.com"
    assert "password" not in str(created)

    token = login(client, "ASHA@example.com")
    profile = client.get(ME, headers=bearer(token))
    assert profile.status_code == 200
    assert profile.json() == created
    assert created["role"] == "user"
    assert created["allow_web_search"] is False


def test_password_is_not_stored_as_text(client: TestClient, session: Session) -> None:
    register(client)
    stored = session.scalars(select(User.password_hash)).one()
    assert stored.startswith("$argon2id$")
    assert PASSWORD not in stored


def test_same_email_in_other_case_is_a_duplicate(client: TestClient, session: Session) -> None:
    register(client, "asha@example.com")
    body = {"email": "ASHA@EXAMPLE.COM", "password": PASSWORD, "full_name": "Other"}
    response = client.post("/api/v1/auth/register", json=body)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"
    assert session.scalar(select(func.count()).select_from(User)) == 1


def test_two_registrations_at_the_same_moment_create_one_user() -> None:
    def attempt(_: int) -> str:
        with Session(get_engine()) as own_session:
            try:
                auth.register(own_session, email="a@example.com", password=PASSWORD, full_name="A")
            except AppError as exc:
                return exc.code
            return "created"

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(attempt, range(4)))
    assert sorted(results) == ["EMAIL_ALREADY_REGISTERED"] * 3 + ["created"]


@pytest.mark.parametrize(
    ("email", "role", "constraint"),
    [
        ("Upper@example.com", "user", "ck_users_email_lowercase"),
        ("a@example.com", "superuser", "ck_users_role_valid"),
    ],
)
def test_database_rejects_bad_users_even_if_the_code_has_a_bug(
    session: Session, email: str, role: str, constraint: str
) -> None:
    session.add(User(email=email, password_hash="x", full_name="x", role=role))
    with pytest.raises(IntegrityError, match=constraint):
        session.commit()


# --- Login ---


def test_every_login_failure_looks_the_same(client: TestClient, session: Session) -> None:
    register(client, "known@example.com")
    register(client, "blocked@example.com")
    session.execute(update(User).where(User.email == "blocked@example.com").values(is_active=False))
    session.commit()

    errors = []
    for email, password in [
        ("known@example.com", "wrong-password"),
        ("unknown@example.com", PASSWORD),
        ("blocked@example.com", PASSWORD),
    ]:
        response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert response.status_code == 401
        assert "set-cookie" not in response.headers
        error = response.json()["error"]
        errors.append((error["code"], error["message"]))
    assert len(set(errors)) == 1


def test_cookie_is_protected(client: TestClient) -> None:
    register(client)
    body = {"email": "asha@example.com", "password": PASSWORD}
    response = client.post("/api/v1/auth/login", json=body)
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "path=/api/v1/auth" in cookie
    assert _cookie(client) not in response.text  # Never where JavaScript could read it.
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["expires_in"] == 900


def test_cookie_needs_https_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://study.example")
    get_settings.cache_clear()
    try:
        client = TestClient(create_app())
        register(client)
        body = {"email": "asha@example.com", "password": PASSWORD}
        response = client.post("/api/v1/auth/login", json=body)
        assert "secure" in response.headers["set-cookie"].lower()
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_old_weak_hash_is_upgraded_at_login(client: TestClient, session: Session) -> None:
    register(client)
    weak = PasswordHasher(time_cost=1, memory_cost=1024).hash(PASSWORD)
    session.execute(update(User).values(password_hash=weak))
    session.commit()
    login(client)
    stored = session.scalars(select(User.password_hash)).one()
    assert stored != weak
    assert not needs_rehash(stored)
    login(client)


def test_password_guessing_is_stopped_per_account(client: TestClient) -> None:
    register(client, "victim@example.com")
    register(client, "other@example.com")
    guess = {"email": "victim@example.com", "password": "wrong-password"}
    codes = [client.post("/api/v1/auth/login", json=guess).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]

    # Even the right password must wait now. Otherwise the limit would be useless.
    blocked = client.post("/api/v1/auth/login", json=guess | {"password": PASSWORD})
    assert blocked.status_code == 429
    assert 0 < int(blocked.headers["Retry-After"]) <= 900

    login(client, "other@example.com")  # Someone else on the same network is not affected.


# --- Access ---


def test_blocking_an_account_works_at_once(client: TestClient, session: Session) -> None:
    register(client)
    token = login(client)
    session.execute(update(User).values(is_active=False))
    session.commit()
    assert client.get(ME, headers=bearer(token)).status_code == 401
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_users_only_see_and_change_themselves(client: TestClient) -> None:
    register(client, "asha@example.com")
    register(client, "ravi@example.com")
    asha, ravi = login(client, "asha@example.com"), login(client, "ravi@example.com")

    changed = client.patch(ME, headers=bearer(asha), json={"full_name": " Asha K "})
    assert changed.status_code == 200
    assert changed.json()["full_name"] == "Asha K"
    assert changed.json()["allow_web_search"] is False  # Not sent, so not changed.

    other = client.get(ME, headers=bearer(ravi)).json()
    assert (other["email"], other["full_name"]) == ("ravi@example.com", "Asha Rao")


@pytest.mark.parametrize(
    "body",
    [{"role": "admin"}, {"id": str(uuid.uuid4())}, {"is_active": True}, {"full_name": None}],
)
def test_protected_fields_cannot_be_changed(client: TestClient, body: dict[str, object]) -> None:
    before = register(client)
    token = login(client)
    assert client.patch(ME, headers=bearer(token), json=body).status_code == 422
    assert client.get(ME, headers=bearer(token)).json() == before


def test_only_admins_pass_the_admin_check(client: TestClient, session: Session) -> None:
    register(client)
    user = session.scalars(select(User)).one()
    with pytest.raises(AppError) as error:
        require_admin(user)
    assert error.value.status_code == 403
    user.role = "admin"
    assert require_admin(user) is user


# --- Refresh and logout ---


def test_refresh_gives_a_new_cookie_and_a_working_token(client: TestClient) -> None:
    register(client)
    login(client)
    old = _cookie(client)
    response = client.post("/api/v1/auth/refresh")
    assert response.status_code == 200
    assert _cookie(client) != old
    assert client.get(ME, headers=bearer(response.json()["access_token"])).status_code == 200


def test_stored_refresh_tokens_are_hashed(client: TestClient, session: Session) -> None:
    register(client)
    login(client)
    stored = session.scalars(select(RefreshToken.token_hash)).one()
    assert stored != _cookie(client)
    assert len(stored) == 64


def test_reused_token_ends_the_whole_login_but_not_other_devices(
    client: TestClient, session: Session
) -> None:
    register(client)
    login(client)
    phone = _cookie(client)
    client.cookies.clear()
    login(client)
    stolen = _cookie(client)
    assert client.post("/api/v1/auth/refresh").status_code == 200
    newest = _cookie(client)

    _make_revoked_tokens_older(session)
    assert _refresh_with(client, stolen) == 401
    assert _refresh_with(client, newest) == 401  # The whole login has ended.
    assert _refresh_with(client, phone) == 200


def test_two_tabs_refreshing_together_do_not_log_the_student_out(client: TestClient) -> None:
    register(client)
    login(client)
    old = _cookie(client)
    assert client.post("/api/v1/auth/refresh").status_code == 200
    newest = _cookie(client)
    assert _refresh_with(client, old) == 401  # Too late, but only by a moment.
    assert _refresh_with(client, newest) == 200


def test_one_token_used_at_the_same_moment_works_only_once(client: TestClient) -> None:
    register(client)
    login(client)
    token = _cookie(client)

    def attempt(_: int) -> str | None:
        with Session(get_engine()) as own_session:
            try:
                return auth.refresh(own_session, token).refresh_token
            except AppError:
                return None

    with ThreadPoolExecutor(5) as pool:
        winners = [result for result in pool.map(attempt, range(5)) if result]
    assert len(winners) == 1
    assert _refresh_with(client, winners[0]) == 200


def test_refreshing_does_not_extend_the_session(client: TestClient, session: Session) -> None:
    register(client)
    login(client)
    client.post("/api/v1/auth/refresh")
    expiries = session.scalars(select(RefreshToken.expires_at)).all()
    assert len(expiries) == 2
    assert len(set(expiries)) == 1


def test_expired_refresh_token_is_rejected_and_later_deleted(
    client: TestClient, session: Session
) -> None:
    register(client)
    login(client)
    session.execute(
        update(RefreshToken).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    session.commit()
    assert client.post("/api/v1/auth/refresh").status_code == 401
    login(client)
    assert session.scalar(select(func.count()).select_from(RefreshToken)) == 1


def test_a_visitor_without_a_cookie_is_not_logged_in(client: TestClient) -> None:
    response = client.post("/api/v1/auth/refresh")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "SESSION_EXPIRED"


@pytest.mark.parametrize("token", ["unknown", ""])
def test_unknown_refresh_token_is_rejected(client: TestClient, token: str) -> None:
    assert _refresh_with(client, token) == 401


def test_logout_ends_this_login_only(client: TestClient) -> None:
    register(client)
    login(client)
    phone = _cookie(client)
    client.cookies.clear()
    login(client)
    laptop = _cookie(client)

    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.cookies.get("refresh_token") is None
    assert _refresh_with(client, laptop) == 401
    assert _refresh_with(client, phone) == 200


def test_deleting_a_user_deletes_their_tokens(client: TestClient, session: Session) -> None:
    register(client)
    login(client)
    session.execute(text("DELETE FROM users"))
    session.commit()
    assert session.scalar(select(func.count()).select_from(RefreshToken)) == 0


# --- Changing the password ---

NEW_PASSWORD = "seven purple kettles"


def _change(client: TestClient, token: str, current: str, new: str) -> Any:
    body = {"current_password": current, "new_password": new}
    return client.post("/api/v1/auth/password", headers=bearer(token), json=body)


def test_changing_the_password_ends_all_other_logins(client: TestClient) -> None:
    register(client)
    login(client)
    phone = _cookie(client)
    client.cookies.clear()
    token = login(client)
    laptop = _cookie(client)

    changed = _change(client, token, PASSWORD, NEW_PASSWORD)
    assert changed.status_code == 200, changed.text
    assert client.get(ME, headers=bearer(changed.json()["access_token"])).status_code == 200
    here = _cookie(client)
    assert _refresh_with(client, phone) == 401
    assert _refresh_with(client, laptop) == 401
    assert _refresh_with(client, here) == 200

    body = {"email": "asha@example.com", "password": PASSWORD}
    assert client.post("/api/v1/auth/login", json=body).status_code == 401
    body["password"] = NEW_PASSWORD
    assert client.post("/api/v1/auth/login", json=body).status_code == 200


def test_changing_the_password_leaves_other_students_alone(client: TestClient) -> None:
    register(client, "ravi@example.com")
    login(client, "ravi@example.com")
    other = _cookie(client)
    register(client)
    assert _change(client, login(client), PASSWORD, NEW_PASSWORD).status_code == 200
    assert _refresh_with(client, other) == 200


def test_the_query_itself_ends_only_the_logins_of_one_student(
    client: TestClient, session: Session
) -> None:
    """Here without the rules of PostgreSQL, which would hide a missing filter."""
    for email in ("asha@example.com", "ravi@example.com"):
        register(client, email)
        login(client, email)
    asha = session.scalar(select(User.id).where(User.email == "asha@example.com"))
    assert asha
    refresh_tokens.revoke_all(session, asha, datetime.now(UTC))
    ended = select(RefreshToken.user_id).where(RefreshToken.revoked_at.is_not(None))
    assert session.scalars(ended).all() == [asha]


def test_a_wrong_or_easy_password_changes_nothing(client: TestClient) -> None:
    register(client)
    token = login(client)
    cookie = _cookie(client)
    wrong = _change(client, token, "not my password", NEW_PASSWORD)
    assert (wrong.status_code, wrong.json()["error"]["code"]) == (403, "WRONG_PASSWORD")
    easy = _change(client, token, PASSWORD, "AshaRao2005!")
    assert (easy.status_code, easy.json()["error"]["code"]) == (422, "PASSWORD_TOO_EASY")
    assert _change(client, token, PASSWORD, "short").status_code == 422
    assert client.post("/api/v1/auth/password", json={}).status_code == 401
    assert _refresh_with(client, cookie) == 200
    login(client)


def test_the_current_password_cannot_be_guessed_forever(client: TestClient) -> None:
    register(client)
    token = login(client)
    for _ in range(10):
        assert _change(client, token, "not my password", NEW_PASSWORD).status_code == 403
    assert _change(client, token, PASSWORD, NEW_PASSWORD).status_code == 429


def test_an_easy_password_cannot_be_registered(client: TestClient) -> None:
    body = {"email": "a@example.com", "password": "Password2026!", "full_name": "Asha"}
    response = client.post("/api/v1/auth/register", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "PASSWORD_TOO_EASY"
    assert "Password2026" not in response.text


def test_two_password_changes_at_the_same_moment(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only one can win, and the other one hears that its password was not saved."""
    register(client)
    token = login(client)
    both_checked = Barrier(2, timeout=10)
    verify = security.verify_password

    def together(password: str, password_hash: str | None) -> bool:
        result: bool = verify(password, password_hash)
        both_checked.wait()
        return result

    monkeypatch.setattr(security, "verify_password", together)
    wanted = ["seven purple kettles", "nine green ladders"]
    with ThreadPoolExecutor() as pool:
        results = list(pool.map(lambda new: _change(client, token, PASSWORD, new), wanted))
    monkeypatch.undo()
    assert sorted(result.status_code for result in results) == [200, 403]
    for new, result in zip(wanted, results, strict=True):
        body = {"email": "asha@example.com", "password": new}
        expected = 200 if result.status_code == 200 else 401
        assert client.post("/api/v1/auth/login", json=body).status_code == expected


def test_a_login_with_the_old_password_loses_against_a_change(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Somebody logs in with the old password at the very moment it is changed."""
    register(client)
    verify = security.verify_password

    def slow(password: str, password_hash: str | None) -> bool:
        result: bool = verify(password, password_hash)
        with Session(get_engine()) as other:
            other.execute(update(User).values(password_hash="changed"))
            other.commit()
        return result

    monkeypatch.setattr(security, "verify_password", slow)
    body = {"email": "asha@example.com", "password": PASSWORD}
    assert client.post("/api/v1/auth/login", json=body).status_code == 401
    assert session.scalar(select(func.count()).select_from(RefreshToken)) == 0


# --- The limit for everything together ---


def test_a_script_cannot_keep_the_server_busy(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(deps, "ALL_PER_USER", RateLimit("all-user", limit=3, window_seconds=60))
    register(client)
    register(client, "ravi@example.com")
    token = login(client)
    codes = [client.get(ME, headers=bearer(token)).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    other = login(client, "ravi@example.com")
    assert client.get(ME, headers=bearer(other)).status_code == 200
