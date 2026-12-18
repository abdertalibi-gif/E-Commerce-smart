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
        env_file=str(_BACKEND_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "Smart E-Commerce Intelligence API"
    api_v1_prefix: str = "/api/v1"

    # Neon PostgreSQL connection string. Required at runtime; never falls back to SQLite.
    database_url: str = ""

    # Startup resilience: retry the initial database connection so a transient
    # DNS/network blip (e.g. "Temporary failure in name resolution") does not
    # crash the API at boot. Failures still surface (fail-closed) after the
    # attempts are exhausted — memory storage is never activated in LIVE mode.
    db_connect_max_attempts: int = 10
    db_connect_retry_delay_sec: float = 3.0

    # Comma-separated frontend origins allowed by CORS (supports ALLOWED_ORIGINS or CORS_ORIGINS)
    allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    cors_origins: str = ""

    # Server-side secret for scraping/ML/mutation endpoint protection (never hardcoded)
    scraper_api_key: str = ""

    # HTTP payload size guard (2 MB default)
    max_request_body_bytes: int = 2_097_152

    # Rate limiting for expensive POST endpoints (disabled automatically in test mode)
    rate_limit_enabled: bool = True
    rate_limit_window_sec: int = 60
    rate_limit_max_requests: int = 30

    # APScheduler & automated collection configuration
    scheduler_enabled: bool = True
    scrape_enabled: bool | None = None
    scrape_interval_seconds: int = 300
    scrape_interval_hours: int = 12  # legacy compatibility
    scrape_timezone: str = "UTC"
    stale_observation_hours: int = 24

    # Per-source schedule policies
    jumia_scrape_enabled: bool = True
    jumia_scrape_interval_seconds: int | None = None
    jumia_max_pages: int = 1

    amazon_scrape_enabled: bool = False
    amazon_scrape_interval_seconds: int = 0

    # Ethical scraping parameters
    scraper_request_timeout_sec: float = 12.0
    scraper_min_delay_sec: float = 2.5
    scraper_max_retries: int = 2

    # Global per-job deadline (independent from the per-HTTP-request timeout).
    # A deadline is enforced cooperatively: the watchdog only *requests* cancellation,
    # never releases a lock that a live worker thread may still be using.
    scraper_job_timeout_sec: float = 600.0
    scraper_watchdog_interval_sec: float = 15.0
    scraper_heartbeat_stale_sec: float = 120.0

    # Progressive catalogue coverage. Disabled by default: turning it on increases
    # the number of requests, so it must stay an explicit, per-source decision.
    scraper_page_rotation_enabled: bool = False

    # Books to Scrape does not require JavaScript. Playwright is only activated when
    # this flag is explicitly set AND the Playwright code path is really executed.
    scraper_use_playwright: bool = False

    @property
    def effective_scrape_enabled(self) -> bool:
        if self.scrape_enabled is not None:
            return bool(self.scrape_enabled)
        return bool(self.scheduler_enabled)

    def get_source_schedule(self, source: str) -> tuple[bool, int, int]:
        """Retourne `(enabled, interval_seconds, max_pages)` selon la politique de la source."""
        default_sec = max(60, int(self.scrape_interval_seconds))
        if source == "jumia":
            sec = int(self.jumia_scrape_interval_seconds or default_sec)
            return self.jumia_scrape_enabled, max(60, sec), max(1, min(5, self.jumia_max_pages))
        if source == "ultrapc":
            sec = int(self.ultrapc_scrape_interval_seconds or default_sec)
            return self.ultrapc_scrape_enabled, max(60, sec), max(1, min(5, self.ultrapc_max_pages))
        if source == "authorized_catalog":
            sec = int(self.authorized_catalog_scrape_interval_seconds or max(300, default_sec))
            return (
                self.authorized_catalog_scrape_enabled,
                max(60, sec),
                max(1, min(5, self.authorized_catalog_max_pages)),
            )
        if source == "amazon":
            return False, max(0, int(self.amazon_scrape_interval_seconds)), 1
        return False, default_sec, 1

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
            if len(self.scraper_api_key.strip()) < 16:
                raise ValueError(
                    "SCRAPER_API_KEY (min 16 characters) is required in production."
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
