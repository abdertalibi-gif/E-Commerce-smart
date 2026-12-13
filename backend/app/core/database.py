from typing import Generator
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Base SQLAlchemy 2.0 declarative class."""


def normalize_database_url(database_url: str) -> str:
    url = (database_url or "").strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg2://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg2://" + url[len("postgresql://") :]
    return url


def build_engine(database_url: str, *, allow_sqlite: bool = False) -> Engine:
    """Build the SQLAlchemy engine.

    PostgreSQL (Neon) is the only runtime database. SQLite is accepted solely when
    ``allow_sqlite`` is explicitly enabled by the isolated test configuration, so a
    missing/invalid DATABASE_URL can never silently fall back to a local file.
    """
    normalized = normalize_database_url(database_url)

    if normalized.startswith("sqlite"):
        if not allow_sqlite:
            raise ValueError(
                "SQLite is forbidden at runtime. Configure DATABASE_URL with the Neon "
                "PostgreSQL connection string."
            )
        return create_engine(
            normalized,
            pool_pre_ping=True,
            connect_args={"check_same_thread": False},
        )

    if not normalized.startswith("postgresql"):
        raise ValueError("Runtime database must be PostgreSQL (Neon). Configure DATABASE_URL.")

    # Force TLS for Neon when the connection string does not specify it explicitly.
    if "neon.tech" in normalized and "sslmode=" not in normalized:
        separator = "&" if "?" in normalized else "?"
        normalized = f"{normalized}{separator}sslmode=require"

    # Neon-friendly pooling: validate connections and recycle them regularly.
    return create_engine(
        normalized,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=5,
        max_overflow=10,
        pool_timeout=30,
    )


def verify_runtime_database(engine: Engine) -> None:
    """Refuse to start the API on any engine other than PostgreSQL/Neon."""
    if engine.dialect.name != "postgresql":
        raise RuntimeError(
            f"Runtime database must be PostgreSQL (Neon); detected '{engine.dialect.name}'."
        )


settings = get_settings()
engine = build_engine(
    settings.database_url,
    allow_sqlite=settings.app_env.strip().lower() == "test",
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database_health(db: Session) -> dict:
    """Verify live database connectivity and report the real runtime engine."""
    db.execute(text("SELECT 1"))
    bind = db.bind
    dialect = bind.dialect.name if bind is not None else "unknown"
    status: dict = {"connected": True, "dialect": dialect}

    if dialect == "postgresql":
        version = db.execute(text("SELECT version()")).scalar_one()
        database_name = db.execute(text("SELECT current_database()")).scalar_one()
        host = (getattr(bind.url, "host", "") or "").lower()
        status.update(
            {
                "database": database_name,
                "server_version": version,
                "provider": "neon" if host.endswith("neon.tech") else "postgresql",
            }
        )

    return status
