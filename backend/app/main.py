"""Creates the FastAPI application."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from anyio.to_thread import current_default_thread_limiter
from fastapi import FastAPI

from app.api import health
from app.api.v1.router import router as v1_router
from app.core.body_limit import BodyLimitMiddleware
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.providers import embeddings, reranker


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Every request that waits keeps a thread, and the default is only 40. So 40 students who
    # wait for an answer would stop the app for everybody else.
    current_default_thread_limiter().total_tokens = get_settings().request_threads
    yield


def create_app() -> FastAPI:
    """A function instead of a global, so each test can build a fresh app."""
    settings = get_settings()
    configure_logging(settings)

    app = FastAPI(
        title="ExamSaathi API",
        version="0.1.0",
        description="Answers questions from your own documents, with page-level citations.",
        lifespan=_lifespan,
    )
    app.add_middleware(
        BodyLimitMiddleware,
        upload_path="/api/v1/documents/upload",
        max_upload_bytes=settings.max_upload_bytes,
    )
    # Added last, so it runs first: refused requests also get a request ID and a log line.
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(v1_router)
    return app


def start() -> FastAPI:
    """What the server runs. Loads the models first, so the first search is not slow."""
    app = create_app()
    embeddings.load()
    if get_settings().rerank_candidates:
        reranker.load()
    return app
