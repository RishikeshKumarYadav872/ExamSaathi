"""Limits how often something may happen, counted in Redis so all API processes share it."""

import hashlib
from dataclasses import dataclass

import structlog
from redis.exceptions import RedisError

from app.core.errors import AppError
from app.core.redis import get_redis

logger = structlog.get_logger()


@dataclass(frozen=True)
class RateLimit:
    name: str
    limit: int
    window_seconds: int


def enforce(rule: RateLimit, identity: str, *, needed: bool = True) -> None:
    """Count one attempt and raise an error if there were too many in this time window.

    needed=False: if Redis is down, continue without counting. Only for harmless requests.
    """
    # Hashed, so emails and IP addresses are not readable in Redis.
    digest = hashlib.sha256(identity.encode()).hexdigest()[:32]
    key = f"ratelimit:{rule.name}:{digest}"
    try:
        # One transaction: a counter can never be left without an expiry time.
        with get_redis().pipeline(transaction=True) as pipe:
            pipe.set(key, 0, ex=rule.window_seconds, nx=True)
            pipe.incr(key)
            pipe.ttl(key)
            _, count, seconds_left = pipe.execute()
    except RedisError as exc:
        if not needed:
            return
        # Refuse instead of allowing unlimited password guesses while Redis is down.
        logger.error("rate_limit_unavailable", error_type=type(exc).__name__)
        raise AppError(
            "SERVICE_UNAVAILABLE", "The service is busy. Please try again soon.", 503
        ) from exc

    if count > rule.limit:
        logger.warning("rate_limited", rule=rule.name)
        raise AppError(
            "TOO_MANY_REQUESTS",
            "Too many attempts. Please wait and try again.",
            429,
            headers={"Retry-After": str(max(seconds_left, 1))},
        )
