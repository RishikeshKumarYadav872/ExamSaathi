"""Application settings, read from environment variables.

The app refuses to start when a required setting is missing. Failing at startup is
better than failing later, in the middle of a student's request.
"""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # The project .env file lives one level above backend/. In Docker the variables
    # are passed in directly, so a missing file is fine.
    model_config = SettingsConfigDict(env_file="../.env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # SecretStr prints as ********, so passwords in these URLs cannot leak into logs.
    database_url: SecretStr
    redis_url: SecretStr

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    """Read the settings once and reuse them."""
    return Settings()
