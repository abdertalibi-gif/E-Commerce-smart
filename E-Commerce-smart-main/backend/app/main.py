from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
import threading
import time

from fastapi import Depends, FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.routes import (
    competitors,
    dashboard,
    live,
    ml,
    prices,
    products,
    reports,
    reviews,
    scraping,
    statistics,
)
from app.core.config import Settings, get_settings
from app.core.database import (
    check_database_health,
    engine,
    get_db,
    verify_runtime_database,
)
from app.core.security import is_scraper_auth_required
from app.scheduler.jobs import scheduler_manager
from app.schemas import HealthResponse
import app.models  # noqa: F401

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("smart_ecommerce.api")

settings = get_settings()
_IS_PROD = settings.app_env.strip().lower() == "production"

_RATE_LIMIT_LOCK = threading.Lock()
_RATE_LIMIT_BUCKETS: dict[tuple[str, str], deque[float]] = defaultdict(deque)
_RATE_LIMITED_PATHS = {
    f"{settings.api_v1_prefix}/reports/pdf",
    f"{settings.api_v1_prefix}/reports/excel",
    f"{settings.api_v1_prefix}/ml/sentiment/predict",
    f"{settings.api_v1_prefix}/ml/train",
    f"{settings.api_v1_prefix}/scraping/jobs",
}


def _resolve_active_settings(fastapi_app: FastAPI) -> Settings:
    override = fastapi_app.dependency_overrides.get(get_settings)
    if override is not None:
        return override()
    return get_settings()


def _verify_database_with_retry(active_settings: Settings) -> str:
    """Verify the Neon/PostgreSQL connection, retrying transient failures.

    A temporary DNS/network error (e.g. "Temporary failure in name resolution")
    must not crash the API at boot. We retry with a fixed delay, then fail
    closed if the database is still unreachable — memory storage is never
    activated in LIVE mode.
    """
    max_attempts = max(1, int(active_settings.db_connect_max_attempts))
    delay = max(0.0, float(active_settings.db_connect_retry_delay_sec))

    verify_runtime_database(engine)
    last_error: Exception | None = None

    for attempt in range(1, max_attempts + 1):
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
                database_name = connection.execute(
                    text("SELECT current_database()")
                ).scalar_one()
            return database_name
        except Exception as exc:  # noqa: BLE001 - surfaced after retries
            last_error = exc
            if attempt < max_attempts:
                logger.warning(
                    "Database connection attempt %s/%s failed (%s); retrying in %.1fs.",
                    attempt,
                    max_attempts,
                    type(exc).__name__,
                    delay,
                )
                time.sleep(delay)

    raise RuntimeError(
        f"Database unreachable after {max_attempts} attempts "
        f"(last error: {type(last_error).__name__}). Refusing to start in "
        f"'{active_settings.app_env}' mode."
    ) from last_error


@asynccontextmanager
async def lifespan(fastapi_app: FastAPI):
    active_settings = _resolve_active_settings(fastapi_app)
    is_test_override = (
        active_settings.app_env.strip().lower() == "test"
        or get_db in fastapi_app.dependency_overrides
    )

    if not is_test_override:
        database_name = _verify_database_with_retry(active_settings)
        host = (engine.url.host or "").lower()
        provider = "neon" if host.endswith("neon.tech") else "postgresql"
        logger.info(
            "Runtime database verified: dialect=%s provider=%s database=%s (schema managed by Alembic).",
            engine.dialect.name,
            provider,
            database_name,
        )
        if active_settings.effective_scrape_enabled:
            scheduler_manager.start()
    else:
        logger.info("Test lifecycle active: skipping global Neon check and APScheduler.")

    logger.info("API started in '%s' mode.", active_settings.app_env)
    try:
        yield
    finally:
        scheduler_manager.shutdown()
        logger.info("API shutdown complete.")


app = FastAPI(
    title=settings.app_name,
    description=(
        "API REST Backend pour Smart E-Commerce Intelligence (Parties 2, 3 & 4) — "
        "Master SDIA, Faculté des Sciences de Meknès, Université Moulay Ismaïl."
    ),
    version="4.0.0",
    openapi_url=None if _IS_PROD else f"{settings.api_v1_prefix}/openapi.json",
    docs_url=None if _IS_PROD else "/docs",
    redoc_url=None if _IS_PROD else "/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key"],
)


@app.middleware("http")
async def security_and_rate_limit_middleware(request: Request, call_next):
    active_settings = _resolve_active_settings(request.app)

    if (
        request.method == "POST"
        and request.url.path in _RATE_LIMITED_PATHS
        and active_settings.rate_limit_enabled
        and active_settings.app_env.strip().lower() != "test"
    ):
        client_ip = request.client.host if request.client else "unknown"
        now_ts = time.monotonic()
        window = max(1, active_settings.rate_limit_window_sec)
        max_reqs = max(1, active_settings.rate_limit_max_requests)
        key = (client_ip, request.url.path)
        with _RATE_LIMIT_LOCK:
            bucket = _RATE_LIMIT_BUCKETS[key]
            while bucket and now_ts - bucket[0] > window:
                bucket.popleft()
            if len(bucket) >= max_reqs:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={"detail": "Trop de requêtes sur cette ressource. Veuillez réessayer plus tard."},
                )
            bucket.append(now_ts)

    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


@app.middleware("http")
async def limit_request_body_size(request: Request, call_next):
    active_settings = _resolve_active_settings(request.app)
    max_bytes = active_settings.max_request_body_bytes
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > max_bytes:
                return JSONResponse(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    content={"detail": f"Taille de requête maximale dépassée ({max_bytes} octets)."},
                )
        except ValueError:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"detail": "En-tête Content-Length invalide."},
            )
    return await call_next(request)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled server error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Erreur interne du serveur."},
    )


@app.get(f"{settings.api_v1_prefix}/health", response_model=HealthResponse, tags=["Health"])
def health_check(
    db: Session = Depends(get_db),
    active_settings: Settings = Depends(get_settings),
):
    auth_req = is_scraper_auth_required(active_settings)
    try:
        db_status = check_database_health(db)
    except Exception:
        logger.exception("Health check database failure")
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "error",
                "app_name": active_settings.app_name,
                "environment": active_settings.app_env,
                "database": {"connected": False, "dialect": "unknown"},
                "scheduler_running": scheduler_manager.is_running,
                "auth_required": auth_req,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
        )

    if active_settings.app_env.strip().lower() == "production":
        db_status = {
            "connected": db_status.get("connected", False),
            "dialect": db_status.get("dialect", "unknown"),
            "provider": db_status.get("provider"),
        }

    return HealthResponse(
        status="ok",
        app_name=active_settings.app_name,
        environment=active_settings.app_env,
        database=db_status,
        scheduler_running=scheduler_manager.is_running,
        auth_required=auth_req,
        timestamp=datetime.now(timezone.utc),
    )


app.include_router(products.router, prefix=settings.api_v1_prefix)
app.include_router(prices.router, prefix=settings.api_v1_prefix)
app.include_router(competitors.router, prefix=settings.api_v1_prefix)
app.include_router(reviews.router, prefix=settings.api_v1_prefix)
app.include_router(scraping.router, prefix=settings.api_v1_prefix)
app.include_router(statistics.router, prefix=settings.api_v1_prefix)
app.include_router(ml.router, prefix=settings.api_v1_prefix)
app.include_router(reports.router, prefix=settings.api_v1_prefix)
app.include_router(live.router, prefix=settings.api_v1_prefix)
app.include_router(dashboard.router, prefix=settings.api_v1_prefix)
