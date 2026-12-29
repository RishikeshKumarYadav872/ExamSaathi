import pytest
from pydantic import ValidationError

from app.core.config import Settings


def _settings() -> Settings:
    # _env_file=None ignores the developer's own .env, so results are the same everywhere.
    return Settings(_env_file=None)


@pytest.mark.parametrize("name", ["DATABASE_URL", "REDIS_URL", "JWT_SECRET"])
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


def test_short_jwt_secret_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "too-short")
    with pytest.raises(ValidationError, match="jwt_secret"):
        _settings()


def test_example_jwt_secret_is_rejected_only_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "change-this-example-value-before-you-deploy")
    monkeypatch.setenv("ENVIRONMENT", "development")
    _settings()
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValidationError, match="jwt_secret is still the example value"):
        _settings()


@pytest.mark.parametrize(
    ("name", "unsafe", "message"),
    [
        ("DATABASE_URL", "postgresql+psycopg://user:changethispassword@db/x", "database password"),
        ("ALLOWED_ORIGINS", "https://study.example,http://study.example", "https://"),
    ],
)
def test_unsafe_settings_are_rejected_only_in_production(
    monkeypatch: pytest.MonkeyPatch, name: str, unsafe: str, message: str
) -> None:
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://study.example")
    monkeypatch.setenv("ENVIRONMENT", "production")
    _settings()
    monkeypatch.setenv(name, unsafe)
    with pytest.raises(ValidationError, match=message):
        _settings()
    monkeypatch.setenv("ENVIRONMENT", "development")
    _settings()


@pytest.mark.parametrize(("size", "overlap"), [("600", "60"), ("100", "100")])
def test_chunk_sizes_that_cannot_work_are_rejected(
    monkeypatch: pytest.MonkeyPatch, size: str, overlap: str
) -> None:
    monkeypatch.setenv("CHUNK_TOKENS", size)
    monkeypatch.setenv("CHUNK_OVERLAP_TOKENS", overlap)
    with pytest.raises(ValidationError, match="chunk_"):
        _settings()
