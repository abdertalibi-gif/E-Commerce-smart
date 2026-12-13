from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Absolute path to backend/.env so configuration loading does not depend on the
# process working directory. Real environment variables / Secrets always win.
_BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", str(_BACKEND_ENV_FILE)),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "Smart E-Commerce Intelligence API"
    api_v1_prefix: str = "/api/v1"

    # Neon PostgreSQL connection string. Required at runtime; never falls back to SQLite.
    database_url: str = ""

    # Comma-separated frontend origins allowed by CORS (supports ALLOWED_ORIGINS or CORS_ORIGINS)
    allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    cors_origins: str = ""

    # Server-side secret for scraping/ML/mutation endpoint protection (never hardcoded)
    scraper_api_key: str = ""

    # HTTP payload size guard (2 MB default)
    max_request_body_bytes: int = 2_097_152

    # APScheduler configuration
    scheduler_enabled: bool = True
    scrape_interval_hours: int = 12

    # Ethical scraping parameters
    scraper_request_timeout_sec: float = 12.0
    scraper_min_delay_sec: float = 2.5

    @property
    def cors_origins_list(self) -> List[str]:
        raw = self.cors_origins.strip() or self.allowed_origins
        return [o.strip() for o in raw.split(",") if o.strip()]

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        url = (value or "").strip()
        if not url:
            raise ValueError(
                "DATABASE_URL is required. Configure the Neon PostgreSQL connection string "
                "through the runtime environment/Secrets."
            )
        return url

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        if self.app_env.strip().lower() == "production":
            if "*" in self.cors_origins_list:
                raise ValueError(
                    "Wildcard CORS ('*') is forbidden in production. Configure explicit origins."
                )

        # SQLite is only allowed inside the isolated test suite.
        if self.app_env.strip().lower() != "test":
            scheme = self.database_url.split("://", 1)[0].lower()
            if scheme.startswith("sqlite"):
                raise ValueError(
                    "SQLite is not supported at runtime. DATABASE_URL must point to Neon PostgreSQL."
                )
            if not scheme.startswith("postgresql") and not scheme.startswith("postgres"):
                raise ValueError(
                    "DATABASE_URL must use a PostgreSQL driver "
                    "(postgresql://... or postgresql+psycopg2://...)."
                )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
