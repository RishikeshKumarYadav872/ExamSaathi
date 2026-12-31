"""Application settings, read from environment variables.

The app refuses to start when a required setting is missing. Failing at startup is
better than failing later, in the middle of a student's request.
"""

from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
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
    database_connections: int = Field(default=20, ge=1, le=200)

    # Signs access tokens. Anyone who knows it can log in as any user.
    jwt_secret: SecretStr = Field(min_length=32)
    access_token_lifetime: timedelta = timedelta(minutes=15)
    refresh_token_lifetime: timedelta = timedelta(days=14)

    # Web addresses that may use the login cookie, separated by commas.
    allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Requests that wait for something, such as Gemini, keep a thread. Threads are cheap.
    request_threads: int = Field(default=100, ge=10, le=1000)
    # How many answers may be written at the same moment. Less than the threads, so that all other
    # pages still work when everybody asks something.
    answers_at_once: int = Field(default=60, ge=1)

    # Uploaded files. The default is the storage/ folder next to backend/.
    storage_dir: Path = Path("../storage")
    max_upload_bytes: int = Field(default=25 * 1024 * 1024, gt=0)
    max_pdf_pages: int = Field(default=500, gt=0)
    max_documents_per_user: int = Field(default=50, gt=0)

    # Filled by scripts/download_model.py.
    models_dir: Path = Path("../models")

    # Chunk sizes, counted in the embedding model's own tokens. It reads at most 512, and
    # adds 2 of its own.
    chunk_tokens: int = Field(default=350, ge=50, le=510)
    chunk_overlap_tokens: int = Field(default=60, ge=0)

    # Writes the answers. Without a key, everything else still works.
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: float = Field(default=30, gt=0)
    # An answer needs three calls, and each can be repeated. After this time we start no new call
    # and tell the student, instead of letting them wait for many minutes.
    answer_timeout_seconds: float = Field(default=90, gt=0)
    # Includes "thinking". An answer that needs more is an error, not half an answer.
    gemini_max_output_tokens: int = Field(default=4096, gt=0)
    # Only for tests: the address of a fake Gemini. Empty means the real one.
    gemini_base_url: str = ""

    # Searches the web, only with the student's permission. Without a key there is no web mode.
    tavily_api_key: SecretStr = SecretStr("")
    # Only tests change this address.
    tavily_base_url: str = "https://api.tavily.com"
    web_search_timeout_seconds: float = Field(default=15, gt=0)
    web_search_results: int = Field(default=5, ge=1, le=10)

    # Search by meaning always runs. Keyword search adds exact names and codes.
    keyword_search: bool = True
    # How many passages each of the two searches passes on. Not less than one search may return.
    search_candidates: int = Field(default=30, ge=30, le=200)
    # Reciprocal Rank Fusion: a higher value makes the first positions less important.
    rrf_constant: int = Field(default=60, ge=1)
    # A second model reads this many of the best results again and helps to order them. 0 = off.
    # Each passage costs time, because this cannot be prepared in advance.
    rerank_candidates: int = Field(default=10, ge=0, le=100)

    # How many passages Gemini gets to read for one question.
    answer_passages: int = Field(default=8, ge=1, le=30)

    # Summaries, quizzes and similar. A part is what Gemini reads at once: 20 passages are about
    # 10 full pages.
    study_part_passages: int = Field(default=20, ge=1, le=50)
    # More parts than this in one summary would use up the free calls of a day.
    study_max_parts: int = Field(default=25, ge=1, le=100)
    # These replies are longer than an answer, and nobody waits in front of the screen.
    study_timeout_seconds: float = Field(default=60, gt=0)
    study_max_output_tokens: int = Field(default=8192, gt=0)

    # Measuring quality. The judge grades answers. Empty: the same model that writes them.
    evaluation_judge_model: str = ""
    # Time between two calls to Gemini. Free keys allow only a few calls per minute.
    evaluation_seconds_between_calls: float = Field(default=4, ge=0, le=60)
    # Written into every result, to know which code was measured. Filled when Docker builds.
    git_commit: str = "unknown"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def allowed_origin_set(self) -> frozenset[str]:
        return frozenset(origin.strip() for origin in self.allowed_origins.split(","))

    @model_validator(mode="after")
    def _reject_example_secret(self) -> Self:
        if self.is_production and self.jwt_secret.get_secret_value().startswith("change"):
            raise ValueError("jwt_secret is still the example value")
        return self

    @model_validator(mode="after")
    def _reject_unsafe_production(self) -> Self:
        if self.is_production:
            if "changethispassword" in self.database_url.get_secret_value():
                raise ValueError("the database password is still the example value")
            # The login cookie is sent only over HTTPS, so with http:// nobody could stay logged in.
            if not all(origin.startswith("https://") for origin in self.allowed_origin_set):
                raise ValueError("allowed_origins must start with https:// in production")
        return self

    @model_validator(mode="after")
    def _keep_threads_free(self) -> Self:
        if self.answers_at_once >= self.request_threads:
            raise ValueError("answers_at_once must be smaller than request_threads")
        return self

    @model_validator(mode="after")
    def _check_overlap(self) -> Self:
        if self.chunk_overlap_tokens >= self.chunk_tokens:
            raise ValueError("chunk_overlap_tokens must be smaller than chunk_tokens")
        return self


@lru_cache
def get_settings() -> Settings:
    """Read the settings once and reuse them."""
    return Settings()
