FROM python:3.12-slim-bookworm

ARG UV_VERSION=0.11.29

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:${PATH}" \
    PYTHONPATH="/app/backend/server"

RUN pip install --no-cache-dir "uv==${UV_VERSION}" \
    && groupadd --system vlmforge \
    && useradd --system --gid vlmforge --home-dir /app vlmforge

WORKDIR /app

COPY pyproject.toml uv.lock ./
COPY backend/package/vlmforge ./backend/package/vlmforge
COPY backend/server ./backend/server

RUN uv sync --frozen --no-dev --package vlmforge-server \
    && mkdir -p /app/logs \
    && chown -R vlmforge:vlmforge /app

USER vlmforge
WORKDIR /app/backend/server

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
