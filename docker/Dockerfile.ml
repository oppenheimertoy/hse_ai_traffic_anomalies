# Образ для ML-сервисов (ml-inference, retrain, train-base): база +
# extra ml (torch CPU, transformers, peft, chronos, mlflow, sklearn).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.7 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH" \
    HF_HOME=/app/hf-cache

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --extra ml

COPY src ./src
COPY schemas ./schemas
RUN uv sync --frozen --no-dev --extra ml

CMD ["tap-ml-inference"]
