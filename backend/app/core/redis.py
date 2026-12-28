"""Redis client. Redis holds the job queue and, from Phase 2, the rate limits."""

from functools import lru_cache

from redis import Redis

from app.core.config import get_settings


@lru_cache
def get_redis() -> Redis:
    return Redis.from_url(
        get_settings().redis_url.get_secret_value(),
        socket_connect_timeout=3,
        socket_timeout=3,
    )
