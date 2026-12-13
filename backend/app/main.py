from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging

from fastapi import Depends, FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.routes import (
    competitors,
    live,
    ml,
    prices,
    products,
    reports,
    reviews,
    scraping,
    statistics,
)
from app.core.config import get_settings
from app.core.database import (
    check_database_health,
    engine,
    get_db,
    verify_runtime_database,
)
from app.scheduler.jobs import scheduler_manager
from app.schemas import HealthResponse
import app.models  # noqa: F401

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("smart_ecommerce.api")

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    verify_runtime_database(engine)
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
        database_name = connection.execute(text("SELECT current_database()")).scalar_one()
    host = (engine.url.host or "").lower()
    provider = "neon" if host.endswith("neon.tech") else "postgresql"
    logger.info(
        "Runtime database verified: dialect=%s provider=%s database=%s (schema managed by Alembic).",
        engine.dialect.name,
        provider,
        database_name,
    )
    scheduler_manager.start()
    logger.info("API started in '%s' mode.", settings.app_env)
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
    openapi_url=f"{settings.api_v1_prefix}/openapi.json",
    docs_url="/docs",
    redoc_url="/redoc",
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
async def limit_request_body_size(request: Request, call_next):
    max_bytes = settings.max_request_body_bytes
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
def health_check(db: Session = Depends(get_db)):
    db_status = check_database_health(db)
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        environment=settings.app_env,
        database=db_status,
        scheduler_running=scheduler_manager.is_running,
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
