# One image for both the API and the worker. Docker Compose picks the command.
FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM python:3.13-slim AS build
COPY --from=uv /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# Dependencies first: Docker reuses this slow layer until the lock file changes.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev

FROM python:3.13-slim
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
WORKDIR /app
# A normal user, so a break-in does not get administrator rights in the container.
RUN useradd --system --no-create-home examsaathi
# Uploaded files. Docker Compose mounts a volume here, which takes over this owner.
ENV STORAGE_DIR=/data/storage
RUN mkdir -p /data/storage && chown -R examsaathi /data/storage
COPY --from=build /app/.venv ./.venv
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
USER examsaathi
EXPOSE 8000
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
