from functools import lru_cache
from typing import List
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "Smart E-Commerce Intelligence API"
    api_v1_prefix: str = "/api/v1"

    # PostgreSQL in production/staging; local SQLite fallback for isolated dev/tests
    database_url: str = "sqlite:///./smart_ecommerce.db"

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

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        if self.app_env.strip().lower() == "production":
            if "*" in self.cors_origins_list:
                raise ValueError(
                    "Wildcard CORS ('*') is forbidden in production. Configure explicit origins."
                )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
