FROM ghcr.io/astral-sh/uv:0.13.7 AS uv

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

RUN groupadd --system holdledger \
    && useradd --system --gid holdledger --home-dir /app holdledger

WORKDIR /app

COPY --from=uv /uv /uvx /bin/
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev \
    && chown -R holdledger:holdledger /app

COPY --chown=holdledger:holdledger alembic.ini ./
COPY --chown=holdledger:holdledger migrations ./migrations

USER holdledger

EXPOSE 8000

CMD ["uvicorn", "holdledger.main:app", "--host", "0.0.0.0", "--port", "8000"]

