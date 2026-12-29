import json

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app


def test_production_logs_are_json_without_the_query_string(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://study.example")
    get_settings.cache_clear()
    try:
        response = TestClient(create_app()).get("/missing?token=private-value")
    finally:
        get_settings.cache_clear()
    line = capsys.readouterr().out.strip()
    entry = json.loads(line)
    assert entry["event"] == "request"
    assert entry["path"] == "/missing"
    assert entry["status"] == 404
    assert entry["request_id"] == response.headers["X-Request-ID"]
    assert "private-value" not in line
