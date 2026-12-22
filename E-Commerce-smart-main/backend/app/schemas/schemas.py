from datetime import datetime
from typing import Generic, List, Literal, Optional, TypeVar
from urllib.parse import urlparse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.urls import sanitize_public_url


def _validate_http_url(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL invalide : seuls les schémas http:// et https:// sont autorisés.")
    return cleaned


def _public_source_url(value: Optional[str]) -> Optional[str]:
    """Never expose a login/checkout page as the provenance of a record."""
    return sanitize_public_url(value)

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    items: List[T]
    total: int
    page: int
    page_size: int
    total_pages: int


class HealthResponse(BaseModel):
    status: str
    app_name: str
    environment: str
    database: dict
    scheduler_running: bool
    auth_required: bool = False
    timestamp: datetime


class SellerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    platform: str
    website_url: str


class PriceOfferOut(BaseModel):
    id: int
    seller_id: int
    seller_name: str
    platform: str
    price: float
    previous_price: Optional[float] = None
    variation_pct: Optional[float] = None
    currency: str
    availability: str
    source: str = "manual"
    source_url: Optional[str] = None
    verification_status: str = "verified"
    collected_at: datetime

    @field_validator("source_url", mode="before")
    @classmethod
    def sanitize_source_url(cls, value: Optional[str]) -> Optional[str]:
        return _public_source_url(value)


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    brand: str
    model_ref: str
    category: str
    description: Optional[str] = None
    image_url: Optional[str] = None
    source: str = "manual"
    source_url: Optional[str] = None
    created_at: datetime
    latest_price: Optional[float] = None
    previous_price: Optional[float] = None
    currency: Optional[str] = None
    platform: Optional[str] = None
    seller_name: Optional[str] = None
    availability: str = "unverified"
    verification_status: str = "unverified"
    avg_rating: Optional[float] = None
    review_count: int = 0
    last_collected_at: Optional[datetime] = None

    @field_validator("source_url", mode="before")
    @classmethod
    def sanitize_source_url(cls, value: Optional[str]) -> Optional[str]:
        return _public_source_url(value)


class ProductDetailOut(ProductOut):
    offers: List[PriceOfferOut] = []


class ProductCreate(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    brand: str = Field(min_length=1, max_length=120)
    model_ref: str = Field(min_length=2, max_length=120)
    category: str = Field(min_length=2, max_length=120)
    description: Optional[str] = None
    image_url: Optional[str] = Field(default=None, max_length=512)
    source_url: Optional[str] = Field(default=None, max_length=512)

    @field_validator("image_url", "source_url")
    @classmethod
    def check_urls(cls, value: Optional[str]) -> Optional[str]:
        return _validate_http_url(value)


class PriceHistoryPointOut(BaseModel):
    id: int
    product_id: int
    seller_id: int
    seller_name: str
    platform: str
    price: float
    currency: str
    availability: str
    source: str = "manual"
    source_url: Optional[str] = None
    verification_status: str = "verified"
    collected_at: datetime
    variation_amount: Optional[float] = None
    variation_pct: Optional[float] = None

    @field_validator("source_url", mode="before")
    @classmethod
    def sanitize_source_url(cls, value: Optional[str]) -> Optional[str]:
        return _public_source_url(value)


class PriceHistoryResponse(BaseModel):
    product_id: int
    product_name: str
    model_ref: str
    total_points: int
    currency: Optional[str] = None
    last_checked_at: Optional[datetime] = None
    last_changed_at: Optional[datetime] = None
    is_stale: bool = False
    data_age_seconds: Optional[int] = None
    insufficient_history: bool = False
    history: List[PriceHistoryPointOut]


class LatestPriceOut(BaseModel):
    product_id: int
    product_name: str
    model_ref: str
    seller_id: Optional[int] = None
    seller_name: Optional[str] = None
    platform: Optional[str] = None
    current_price: Optional[float] = None
    previous_price: Optional[float] = None
    variation_amount: Optional[float] = None
    variation_pct: Optional[float] = None
    currency: Optional[str] = None
    availability: str = "unverified"
    source: str = "manual"
    source_url: Optional[str] = None
    verification_status: str = "unverified"
    price_observed_at: Optional[datetime] = None
    last_checked_at: Optional[datetime] = None
    last_changed_at: Optional[datetime] = None
    is_stale: bool = False
    data_age_seconds: Optional[int] = None
    observations_count: int = 0

    @field_validator("source_url", mode="before")
    @classmethod
    def sanitize_source_url(cls, value: Optional[str]) -> Optional[str]:
        return _public_source_url(value)


class ComparisonOfferOut(BaseModel):
    platform: str
    seller_name: str
    price: float
    previous_price: Optional[float] = None
    currency: str
    availability: str
    source: str = "manual"
    source_url: Optional[str] = None
    verification_status: str = "verified"
    collected_at: datetime

    @field_validator("source_url", mode="before")
    @classmethod
    def sanitize_source_url(cls, value: Optional[str]) -> Optional[str]:
        return _public_source_url(value)


class ComparisonResponse(BaseModel):
    model_ref: str
    product_id: int
    product_name: str
    brand: str
    category: str
    currency: Optional[str] = None
    comparable: bool = True
    coherence_warnings: List[str] = []
    offers: List[ComparisonOfferOut]
    min_price: Optional[float] = None
    max_price: Optional[float] = None
    spread_amount: Optional[float] = None
    spread_pct: Optional[float] = None
    cheapest_platform: Optional[str] = None
    last_collected_at: Optional[datetime] = None


class CompetitorOut(BaseModel):
    seller_id: int
    seller_name: str
    platform: str
    website_url: str
    products_tracked: int
    avg_price: Optional[float] = None
    currency: Optional[str] = None
    price_index_vs_market: Optional[float] = None
    avg_rating: Optional[float] = None
    total_reviews: int
    top_categories: List[str]
    stock_reliability_pct: Optional[float] = None


class ReviewOut(BaseModel):
    id: int
    product_id: int
    product_name: str
    seller_id: int
    seller_name: str
    platform: str
    rating: int
    review_text: str
    author: Optional[str] = None
    source: str = "manual"
    source_url: Optional[str] = None
    verification_status: str = "verified"
    review_date: datetime
    collected_at: datetime

    @field_validator("source_url", mode="before")
    @classmethod
    def sanitize_source_url(cls, value: Optional[str]) -> Optional[str]:
        return _public_source_url(value)


class OverviewStatisticsOut(BaseModel):
    total_products: int
    primary_currency: Optional[str] = None
    avg_price: Optional[float] = None
    min_price: Optional[float] = None
    max_price: Optional[float] = None
    avg_rating: Optional[float] = None
    total_reviews: int
    competitors_monitored: int
    price_changes_detected: int
    last_updated_at: Optional[datetime] = None
    category_distribution: List[dict]
    platform_summary: List[dict]
    currency_breakdown: List[dict] = []


class MarketTrendsOut(BaseModel):
    primary_currency: Optional[str] = None
    series: List[dict]
    category_variations: List[dict]
    last_updated_at: Optional[datetime] = None


class ScrapingJobCreate(BaseModel):
    source: str = Field(pattern="^(amazon|jumia)$")
    target_url: Optional[str] = Field(default=None, max_length=512)
    max_pages: int = Field(default=1, ge=1, le=5)
    async_mode: bool = False

    @field_validator("target_url")
    @classmethod
    def check_target_url(cls, value: Optional[str]) -> Optional[str]:
        return _validate_http_url(value)


class ScrapingJobProgressOut(BaseModel):
    current: int = 0
    total: Optional[int] = None
    measurable: bool = False
    pct: Optional[float] = None


class ScrapingJobEventOut(BaseModel):
    seq: int
    event: str
    job_id: int
    source: str
    status: str
    monitor_status: str
    timestamp: datetime
    activity: str
    counters: dict
    progress: dict
    data: dict = {}


class ScrapingJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    status: str
    monitor_status: Optional[str] = None
    started_at: datetime
    finished_at: Optional[datetime] = None
    duration_seconds: Optional[float] = None
    elapsed_seconds: Optional[float] = None
    heartbeat_at: Optional[datetime] = None
    last_checked_at: Optional[datetime] = None
    products_collected: int
    products_examined: Optional[int] = None
    prices_detected: Optional[int] = None
    price_changes: Optional[int] = None
    prices_unchanged: Optional[int] = None
    rejected_count: Optional[int] = None
    verification_writes: Optional[int] = None
    pages_visited: Optional[int] = None
    error_count: Optional[int] = None
    errors: Optional[str] = None
    current_activity: Optional[str] = None
    progress: Optional[ScrapingJobProgressOut] = None


class ScrapingJobDetailOut(ScrapingJobOut):
    last_seq: int = 0
    events: List[ScrapingJobEventOut] = []



class DataSourceStatusOut(BaseModel):
    id: str
    name: str
    platform: str
    base_url: str
    automation_policy: str
    scraper_mode: str
    is_executable: bool
    enabled: bool = True
    connection_status: str
    monitor_status: str = "ACTIVE"
    interval_seconds: int = 300
    last_collected_at: Optional[datetime] = None
    last_checked_at: Optional[datetime] = None
    last_changed_at: Optional[datetime] = None
    next_run_at: Optional[datetime] = None
    last_attempt_at: Optional[datetime] = None
    last_attempt_status: Optional[str] = None
    last_error_code: Optional[str] = None
    last_error_message: Optional[str] = None
    scheduler_status: str = "STOPPED"
    stale: bool = False
    data_age_seconds: Optional[int] = None
    products_scraped: int
    products_examined: int = 0
    prices_changed: int = 0
    prices_unchanged: int = 0
    rejected_count: int = 0
    error_count: int = 0
    duration_seconds: Optional[float] = None
    last_job_status: Optional[str] = None
    last_started_at: Optional[datetime] = None
    last_finished_at: Optional[datetime] = None
    last_success_at: Optional[datetime] = None
    active_job_id: Optional[int] = None
    heartbeat_at: Optional[datetime] = None
    notes: str


class ScrapingNextRunOut(BaseModel):
    source: str
    enabled: bool
    monitor_status: str
    interval_seconds: int
    timezone: str = "UTC"
    next_run_at: Optional[datetime] = None
    last_run_at: Optional[datetime] = None
    reason: Optional[str] = None


class ScrapingSystemStatusOut(BaseModel):
    scheduler_running: bool
    scrape_enabled: bool
    scrape_interval_seconds: int
    timezone: str
    lock_owner_pid: Optional[int] = None
    active_sources: int
    running_sources: int
    unavailable_sources: int
    blocked_sources: int
    disabled_sources: int
    last_cycle_at: Optional[datetime] = None
    next_scheduled_run_at: Optional[datetime] = None
    sources: List[DataSourceStatusOut]


class DashboardRefreshStatusOut(BaseModel):
    server_time: datetime
    scheduler_running: bool
    scrape_interval_seconds: int
    recommended_poll_seconds: int = 15
    last_collection_at: Optional[datetime] = None
    last_successful_collection_at: Optional[datetime] = None
    last_job_finished_at: Optional[datetime] = None
    last_price_change_at: Optional[datetime] = None
    next_scheduled_run_at: Optional[datetime] = None
    active_sources_count: int
    unavailable_sources_count: int
    blocked_sources_count: int
    disabled_sources_count: int
    products_verified_count: int
    prices_changed_count: int
    prices_unchanged_count: int
    collection_errors_count: int
    rejected_records_count: int
    stale_observations_count: int
    stale_products_count: int = 0
    stale_threshold_hours: int
    verification_persistence_enabled: bool = False
    watchdog_running: bool = False
    sources: List[DataSourceStatusOut]


class ReportFilterRequest(BaseModel):
    title: Optional[str] = "SMART E-COMMERCE INTELLIGENCE"
    period: Optional[Literal["all", "7d", "30d", "90d", "12m", "custom"]] = "all"
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    source: Optional[str] = "all"
    category: Optional[str] = "all"
    sections: Optional[List[str]] = Field(
        default_factory=lambda: [
            "executive_summary",
            "product_analysis",
            "price_analysis",
            "competitor_analysis",
            "customer_reviews",
            "ai_ml",
            "data_sources",
        ]
    )


class ReportPreviewOut(BaseModel):
    title: str
    generated_at: datetime
    period_label: str
    source_filter: str
    category_filter: str
    total_products: int
    total_prices: int
    total_sellers: int
    total_reviews: int
    active_sources: int
    detected_anomalies: int
    forecasts_available: int
    clusters_available: int
    recommendations_available: int
    categories_covered: List[str]
    sections_selected: List[str]
    sample_products: List[dict] = []
