"""Limits that keep the app usable when somebody, or everybody, does too much."""

from collections.abc import Iterator

import pytest
from anyio.to_thread import current_default_thread_limiter
from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.rate_limit import RateLimit, enforce
from app.services.steps import Step, Steps, answer_slots, run, with_slot

RULE = RateLimit("test", limit=1, window_seconds=60)


def _calls(dependant: Dependant) -> set[object]:
    calls: set[object] = {dependant.call}
    return calls.union(*(_calls(inner) for inner in dependant.dependencies))


def test_every_address_needs_a_login_and_so_has_a_limit(app: FastAPI) -> None:
    """get_current_user() counts all requests of a student. These are the only exceptions, and
    the first three have limits of their own."""
    found: list[APIRoute] = []

    def collect(routes: list[object]) -> None:
        for route in routes:
            if isinstance(route, APIRoute):
                found.append(route)
            else:
                inner = getattr(route, "original_router", None) or getattr(route, "app", None)
                collect(getattr(inner, "routes", []))

    collect(list(app.routes))
    assert len(found) > 25
    without_login = {r.path for r in found if get_current_user not in _calls(r.dependant)}
    assert {path.removeprefix("/api/v1").removeprefix("/auth") for path in without_login} == {
        "/register",
        "/login",
        "/refresh",
        "/logout",
        "/health",
        "/ready",
    }


def test_without_redis_only_harmless_requests_continue() -> None:
    enforce(RULE, "somebody", needed=False)
    with pytest.raises(AppError) as caught:
        enforce(RULE, "somebody")
    assert caught.value.status_code == 503


def test_more_requests_than_usual_can_wait_at_the_same_time(app: FastAPI) -> None:
    threads = []

    @app.get("/threads")
    async def count() -> None:
        threads.append(current_default_thread_limiter().total_tokens)

    with TestClient(app) as client:
        client.get("/threads")
    assert threads == [get_settings().request_threads] == [100]


def test_answers_never_take_every_thread() -> None:
    settings = get_settings().model_dump()
    with pytest.raises(ValidationError, match="answers_at_once"):
        Settings(**{**settings, "request_threads": 50, "answers_at_once": 50})


def _work() -> Steps[str]:
    yield Step("searching")
    return "ready"


def _broken() -> Steps[str]:
    yield Step("searching")
    raise RuntimeError


@pytest.fixture
def one_slot(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(get_settings(), "answers_at_once", 1)
    answer_slots.cache_clear()
    yield
    answer_slots.cache_clear()


@pytest.mark.usefixtures("one_slot")
def test_one_answer_too_many_is_refused_at_once() -> None:
    first = with_slot(_work())
    next(first)
    with pytest.raises(AppError) as caught:
        next(with_slot(_work()))
    assert (caught.value.code, caught.value.status_code) == ("TOO_BUSY", 503)
    first.close()  # The student pressed Stop.
    assert run(with_slot(_work())) == "ready"
    with pytest.raises(RuntimeError):
        run(with_slot(_broken()))
    assert run(with_slot(_work())) == "ready"
    with_slot(_work()).close()  # Never started, so it never had a place.
    second = with_slot(_work())
    next(second)
    with pytest.raises(AppError):
        next(with_slot(_work()))
    second.close()
