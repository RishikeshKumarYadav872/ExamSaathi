"""Run against real PostgreSQL and Redis: pytest -m integration (after migrations)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.database import get_engine
from app.core.redis import get_redis
from app.worker.celery_app import ping

pytestmark = pytest.mark.integration


def test_ready_with_real_services(client: TestClient) -> None:
    response = client.get("/ready")
    assert response.status_code == 200, response.text


def test_pgvector_finds_the_nearest_vector() -> None:
    query = text(
        "SELECT name FROM (VALUES ('near', '[1,0,0]'::vector), ('far', '[0,1,0]'::vector))"
        " AS items(name, embedding) ORDER BY embedding <=> '[0.9,0.1,0]'::vector LIMIT 1"
    )
    with get_engine().connect() as connection:
        assert connection.execute(query).scalar_one() == "near"


def test_job_reaches_the_queue() -> None:
    queue = "integration-test"
    get_redis().delete(queue)
    try:
        ping.apply_async(queue=queue)
        assert get_redis().llen(queue) == 1
    finally:
        get_redis().delete(queue)
