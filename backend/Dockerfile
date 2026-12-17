FROM python:3.12-slim-bookworm AS dependencies

COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /usr/local/bin/
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy
WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM python:3.12-slim-bookworm AS runtime

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

RUN groupadd --system --gid 10001 deskguard \
    && useradd --system --uid 10001 --gid deskguard --home-dir /app deskguard \
    && mkdir -p /app/data \
    && chown deskguard:deskguard /app/data

COPY --from=dependencies /app/.venv /app/.venv
COPY --chown=deskguard:deskguard app/ /app/app/
COPY --chown=deskguard:deskguard alembic/ /app/alembic/
COPY --chown=deskguard:deskguard alembic.ini /app/alembic.ini
COPY --chown=deskguard:deskguard evals/ /app/evals/

USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
