FROM python:3.12-slim

WORKDIR /app

# Copy metadata first for better layer caching.
COPY pyproject.toml README.md ./
COPY src/ ./src/
COPY alembic.ini ./
COPY migrations/ ./migrations/
COPY scripts/ ./scripts/

RUN pip install --no-cache-dir ".[api,postgres]"

# Default local/SQLite path. Render overrides this with DATABASE_URL.
ENV DAG_SCHEDULER_DB=/app/data/scheduler.db
RUN mkdir -p /app/data

EXPOSE 8000

# Render sets PORT and provides a startCommand for migrations.
# The default supports local Docker Compose and plain container deployments.
CMD ["sh", "-c", "uvicorn api.app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
