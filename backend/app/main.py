"""Creates the FastAPI application."""

from fastapi import FastAPI

from app.api import health
from app.api.v1.router import router as v1_router
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware


def create_app() -> FastAPI:
    """A function instead of a global, so each test can build a fresh app."""
    settings = get_settings()
    configure_logging(settings)

    app = FastAPI(
        title="ExamSaathi API",
        version="0.1.0",
        description="Answers questions from your own documents, with page-level citations.",
    )
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(v1_router)
    return app
