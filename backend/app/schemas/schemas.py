from datetime import datetime
from typing import Generic, List, Optional, TypeVar
from pydantic import BaseModel, ConfigDict, Field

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
    currency: str = "MAD"
    platform: Optional[str] = None
    seller_name: Optional[str] = None
    availability: str = "unverified"
    verification_status: str = "unverified"
    avg_rating: Optional[float] = None
    review_count: int = 0
    last_collected_at: Optional[datetime] = None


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


class PriceHistoryResponse(BaseModel):
    product_id: int
    product_name: str
    model_ref: str
    total_points: int
    history: List[PriceHistoryPointOut]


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
    avg_price: float
    currency: Optional[str] = None
    price_index_vs_market: float
    avg_rating: Optional[float] = None
    total_reviews: int
    top_categories: List[str]
    stock_reliability_pct: float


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
    source: str = Field(pattern="^(amazon|jumia|ultrapc|authorized_catalog)$")
    target_url: Optional[str] = Field(default=None, max_length=512)
    max_pages: int = Field(default=1, ge=1, le=5)


class ScrapingJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    status: str
    started_at: datetime
    finished_at: Optional[datetime] = None
    products_collected: int
    errors: Optional[str] = None


class DataSourceStatusOut(BaseModel):
    id: str
    name: str
    platform: str
    base_url: str
    automation_policy: str
    scraper_mode: str
    is_executable: bool
    connection_status: str
    last_collected_at: Optional[datetime] = None
    products_scraped: int
    last_job_status: Optional[str] = None
    notes: str


class ReportFilterRequest(BaseModel):
    title: Optional[str] = "SMART E-COMMERCE INTELLIGENCE"
    period: Optional[str] = "all"  # 'all', '7d', '30d', '90d', 'custom'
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
