import pytest
from pydantic import ValidationError

from app.core.config import Settings


def _settings() -> Settings:
    # _env_file=None ignores the developer's own .env, so results are the same everywhere.
    return Settings(_env_file=None)


@pytest.mark.parametrize("name", ["DATABASE_URL", "REDIS_URL"])
def test_missing_required_setting_stops_startup(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.delenv(name)
    with pytest.raises(ValidationError, match=name.lower()):
        _settings()


def test_unknown_environment_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "prod")
    with pytest.raises(ValidationError, match="environment"):
        _settings()


def test_passwords_are_hidden_when_settings_are_printed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:s3cret-pw@db/x")
    assert "s3cret-pw" not in repr(_settings())
