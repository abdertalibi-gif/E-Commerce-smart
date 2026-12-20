#!/bin/sh
set -e

echo "[entrypoint] Checking database readiness..."
python - <<'PY'
import time
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import build_engine

settings = get_settings()
engine = build_engine(settings.database_url)

for attempt in range(1, 31):
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            version = conn.execute(text("SELECT version()")).scalar_one()
            database = conn.execute(text("SELECT current_database()")).scalar_one()
        print(f"[entrypoint] PostgreSQL ready: database={database} version={version.split(',')[0]}")
        break
    except Exception as exc:
        print(
            f"[entrypoint] Waiting for PostgreSQL ({attempt}/30): "
            f"{type(exc).__name__}"
        )
        time.sleep(2)
else:
    engine.dispose()
    raise SystemExit("PostgreSQL did not become ready in time.")

engine.dispose()
PY

echo "[entrypoint] Running Alembic migrations..."
alembic -c alembic.ini upgrade head

echo "[entrypoint] Starting Uvicorn API server..."
exec uvicorn app.main:app \
    --host 0.0.0.0 \
    --port 8000 \
    --workers "${UVICORN_WORKERS:-1}" \
    --proxy-headers
