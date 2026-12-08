#!/bin/sh
set -e

echo "[entrypoint] Checking database readiness..."
python - <<'PY'
import os, time
from sqlalchemy import create_engine, text

from app.core.database import normalize_database_url

db_url = normalize_database_url(os.getenv("DATABASE_URL", "sqlite:///./smart_ecommerce.db"))
if db_url.startswith("postgresql"):
    for attempt in range(1, 31):
        try:
            engine = create_engine(db_url, pool_pre_ping=True, pool_recycle=300)
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            print("[entrypoint] PostgreSQL is ready.")
            break
        except Exception as exc:
            print(f"[entrypoint] Waiting for PostgreSQL ({attempt}/30): {exc}")
            time.sleep(2)
    else:
        raise SystemExit("PostgreSQL did not become ready in time.")
else:
    print("[entrypoint] Using SQLite database configuration.")
PY

echo "[entrypoint] Running Alembic migrations..."
alembic -c alembic.ini upgrade head

echo "[entrypoint] Starting Uvicorn API server..."
exec uvicorn app.main:app \
    --host 0.0.0.0 \
    --port 8000 \
    --workers "${UVICORN_WORKERS:-1}" \
    --proxy-headers
