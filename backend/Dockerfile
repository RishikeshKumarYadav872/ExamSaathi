# One image for both the API and the worker. Docker Compose picks the command.
FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM python:3.13-slim AS build
COPY --from=uv /uv /bin/uv
# UV_NO_CACHE: otherwise every downloaded package stays in this stage a second time.
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_NO_CACHE=1
WORKDIR /app
# Dependencies first: Docker reuses this slow layer until the lock file changes.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev

# The local models. Their own stage, so Docker downloads them again only if the script changes.
FROM python:3.13-slim AS models
COPY scripts/download_model.py .
RUN python download_model.py /models

FROM python:3.13-slim
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
WORKDIR /app
# A normal user, so a break-in does not get administrator rights in the container.
RUN useradd --system --no-create-home examsaathi
# Uploaded files. Docker Compose mounts a volume here, which takes over this owner.
ENV STORAGE_DIR=/data/storage
ENV MODELS_DIR=/app/models
RUN mkdir -p /data/storage && chown -R examsaathi /data/storage
COPY --from=build /app/.venv ./.venv
COPY --from=models /models ./models
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
# The questions and sample documents that quality is measured with.
COPY evaluation/questions.json ./evaluation/
COPY evaluation/documents ./evaluation/documents
# Which code is inside, so that a measurement can say what it measured.
ARG GIT_COMMIT=unknown
ENV GIT_COMMIT=$GIT_COMMIT
USER examsaathi
EXPOSE 8000
CMD ["uvicorn", "app.main:start", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
