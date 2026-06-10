# Образ для python-сервисов пайплайна (normalizer, aggregator, drift,
# inventory, collector-api). Команда задаётся в compose/systemd:
#   docker run ... tap-normalizer
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.7 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
COPY schemas ./schemas
RUN uv sync --frozen --no-dev

CMD ["tap-normalizer"]
