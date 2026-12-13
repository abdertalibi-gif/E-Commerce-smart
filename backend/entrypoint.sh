#!/bin/sh
set -e

echo "[entrypoint] Checking database readiness..."
python - <<'PY'
import os, time
from sqlalchemy import create_engine, text

from app.core.database import normalize_database_url

raw_url = os.getenv("DATABASE_URL", "").strip()
if not raw_url:
    raise SystemExit("DATABASE_URL is required (Neon PostgreSQL connection string).")

db_url = normalize_database_url(raw_url)
if not db_url.startswith("postgresql"):
    raise SystemExit("Only PostgreSQL (Neon) is supported at runtime; SQLite fallback is disabled.")

for attempt in range(1, 31):
    try:
        engine = create_engine(db_url, pool_pre_ping=True, pool_recycle=300)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            version = conn.execute(text("SELECT version()")).scalar_one()
            database = conn.execute(text("SELECT current_database()")).scalar_one()
        print(f"[entrypoint] PostgreSQL ready: database={database} version={version.split(',')[0]}")
        break
    except Exception as exc:
        print(f"[entrypoint] Waiting for PostgreSQL ({attempt}/30): {exc}")
        time.sleep(2)
else:
    raise SystemExit("PostgreSQL did not become ready in time.")
PY

echo "[entrypoint] Running Alembic migrations..."
alembic -c alembic.ini upgrade head

echo "[entrypoint] Starting Uvicorn API server..."
exec uvicorn app.main:app \
    --host 0.0.0.0 \
    --port 8000 \
    --workers "${UVICORN_WORKERS:-1}" \
    --proxy-headers
