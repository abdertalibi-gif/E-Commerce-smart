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


def build_engine(database_url: str) -> Engine:
    normalized = normalize_database_url(database_url)
    if normalized.startswith("sqlite"):
        return create_engine(
            normalized,
            pool_pre_ping=True,
            connect_args={"check_same_thread": False},
        )
    return create_engine(
        normalized,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=5,
        max_overflow=10,
    )


settings = get_settings()
engine = build_engine(settings.database_url)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database_health(db: Session) -> dict:
    """Verify live database connectivity using a parameterized SELECT 1 query."""
    db.execute(text("SELECT 1"))
    dialect = db.bind.dialect.name if db.bind is not None else "unknown"
    return {"connected": True, "dialect": dialect}
