import type {
  CompetitorProfile,
  CustomerReview,
  DateRangeOption,
  LiveDataSourceItem,
  PlatformName,
  PriceComparisonEntry,
  Product,
  ScrapingJobRecord,
} from '../types';
import { apiBlobRequest, apiRequest, DEFAULT_API_CONFIG } from './apiClient';

export interface DashboardSummary {
  sourceLabel?: string;
  lastUpdatedAt: string | null;
  totalProducts: number;
  primaryCurrency?: string | null;
  avgPriceMad: number | null;
  minPriceMad: number | null;
  maxPriceMad: number | null;
  avgRating: number | null;
  totalReviews: number;
  competitorsMonitored: number;
  priceChangesDetected: number;
  platformSummary?: { platform: string; currency: string; offers: number; avg_price: number }[];
  currencyBreakdown?: {
    currency: string;
    offers: number;
    products: number;
    avg_price: number;
    min_price: number;
    max_price: number;
  }[];
}

interface BackendProductOut {
  id: number;
  name: string;
  brand: string;
  model_ref: string;
  category: string;
  description: string | null;
  image_url: string | null;
  source?: string;
  source_url?: string | null;
  created_at: string;
  latest_price: number | null;
  previous_price: number | null;
  currency: string;
  platform: string | null;
  seller_name: string | null;
  availability: string;
  verification_status?: string;
  avg_rating: number | null;
  review_count: number;
  last_collected_at: string | null;
}

interface BackendPaginated<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

interface BackendOverviewOut {
  total_products: number;
  primary_currency?: string | null;
  avg_price: number | null;
  min_price: number | null;
  max_price: number | null;
  avg_rating: number | null;
  total_reviews: number;
  competitors_monitored: number;
  price_changes_detected: number;
  last_updated_at: string | null;
  platform_summary?: { platform: string; currency: string; offers: number; avg_price: number }[];
  currency_breakdown?: {
    currency: string;
    offers: number;
    products: number;
    avg_price: number;
    min_price: number;
    max_price: number;
  }[];
}

interface BackendComparisonOut {
  model_ref: string;
  product_id: number;
  product_name: string;
  brand: string;
  category: string;
  currency?: string | null;
  comparable?: boolean;
  coherence_warnings?: string[];
  offers: {
    platform: string;
    seller_name: string;
    price: number;
    previous_price: number | null;
    currency: string;
    availability: string;
    source?: string;
    source_url?: string | null;
    verification_status?: string;
    collected_at: string;
  }[];
  min_price: number | null;
  max_price: number | null;
  spread_amount: number | null;
  spread_pct: number | null;
  cheapest_platform: string | null;
  last_collected_at: string | null;
}

interface BackendCompetitorOut {
  seller_id: number;
  seller_name: string;
  platform: string;
  website_url: string;
  products_tracked: number;
  avg_price: number;
  currency?: string | null;
  price_index_vs_market: number;
  avg_rating: number | null;
  total_reviews: number;
  top_categories: string[];
  stock_reliability_pct: number;
}

interface BackendReviewOut {
  id: number;
  product_id: number;
  product_name: string;
  seller_id: number;
  seller_name: string;
  platform: string;
  rating: number;
  review_text: string;
  author?: string | null;
  source?: string;
  source_url?: string | null;
  verification_status?: string;
  review_date: string;
  collected_at: string;
}

export interface BackendDatabaseHealth {
  connected: boolean;
  dialect: string;
  database?: string | null;
  server_version?: string | null;
  provider?: string | null;
}

export interface BackendHealthOut {
  status: string;
  app_name: string;
  environment: string;
  database: BackendDatabaseHealth;
  scheduler_running: boolean;
  timestamp: string;
}

export function getDatabaseSourceLabel(database: BackendDatabaseHealth): string {
  if (!database.connected) return 'Base de données non vérifiée';
  if (database.dialect !== 'postgresql') {
    return `Base de données non vérifiée (${database.dialect})`;
  }
  return database.provider === 'neon' ? 'FastAPI · Neon PostgreSQL' : 'FastAPI · PostgreSQL';
}

function normalizePlatform(raw: string | null): PlatformName {
  return raw?.trim() || 'Source inconnue';
}

function mapCategory(raw: string): string {
  return raw?.trim() || 'Non classé';
}

function mapBackendProduct(item: BackendProductOut): Product {
  const plat = normalizePlatform(item.platform);
  const point: Product['priceHistory'][number] = {
    date: (item.last_collected_at ?? item.created_at).slice(0, 10),
    currency: item.currency,
  };
  if (item.latest_price !== null) {
    point[plat] = item.latest_price;
  }
  return {
    id: String(item.id),
    sku: item.model_ref,
    modelRef: item.model_ref,
    name: item.name,
    brand: item.brand,
    category: mapCategory(item.category),
    platform: plat,
    seller: item.seller_name ?? plat,
    currentPrice: item.latest_price ?? 0,
    previousPrice: item.previous_price ?? undefined,
    currency: item.currency,
    rating: item.avg_rating,
    reviewCount: item.review_count,
    collectedAt: item.last_collected_at ?? item.created_at,
    imageUrl: item.image_url ?? undefined,
    fallbackIcon: 'laptop',
    specs: item.description ? [item.description] : [item.category],
    availability:
      item.availability === 'in_stock' ||
      item.availability === 'low_stock' ||
      item.availability === 'out_of_stock'
        ? item.availability
        : 'unverified',
    source: item.source ?? 'manual',
    sourceUrl: item.source_url ?? null,
    verificationStatus: item.verification_status ?? 'unverified',
    priceHistory: item.latest_price !== null ? [point] : [],
  };
}

export const intelligenceService = {
  async checkBackendHealth(baseUrl = DEFAULT_API_CONFIG.baseUrl): Promise<BackendHealthOut> {
    return apiRequest<BackendHealthOut>('/health', undefined, baseUrl);
  },

  async getDashboardSummary(
    _range: DateRangeOption,
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<DashboardSummary> {
    const [stats, health] = await Promise.all([
      apiRequest<BackendOverviewOut>('/statistics/overview', undefined, baseUrl),
      apiRequest<BackendHealthOut>('/health', undefined, baseUrl).catch(() => null),
    ]);
    return {
      sourceLabel: health
        ? getDatabaseSourceLabel(health.database)
        : 'Base de données non vérifiée',
      lastUpdatedAt: stats.last_updated_at,
      totalProducts: stats.total_products,
      primaryCurrency: stats.primary_currency ?? null,
      avgPriceMad: stats.avg_price !== null ? Number(stats.avg_price.toFixed(2)) : null,
      minPriceMad: stats.min_price !== null ? Number(stats.min_price.toFixed(2)) : null,
      maxPriceMad: stats.max_price !== null ? Number(stats.max_price.toFixed(2)) : null,
      avgRating: stats.avg_rating !== null ? Number(stats.avg_rating.toFixed(2)) : null,
      totalReviews: stats.total_reviews,
      competitorsMonitored: stats.competitors_monitored,
      priceChangesDetected: stats.price_changes_detected,
      platformSummary: stats.platform_summary ?? [],
      currencyBreakdown: stats.currency_breakdown ?? [],
    };
  },

  async getProducts(baseUrl = DEFAULT_API_CONFIG.baseUrl): Promise<Product[]> {
    const firstPage = await apiRequest<BackendPaginated<BackendProductOut>>(
      '/products?page=1&page_size=100',
      undefined,
      baseUrl
    );
    const allItems = [...firstPage.items];
    const maxPages = Math.min(firstPage.total_pages, 10);
    if (maxPages > 1) {
      const restPages = await Promise.all(
        Array.from({ length: maxPages - 1 }, (_, i) =>
          apiRequest<BackendPaginated<BackendProductOut>>(
            `/products?page=${i + 2}&page_size=100`,
            undefined,
            baseUrl
          )
        )
      );
      for (const p of restPages) {
        allItems.push(...p.items);
      }
    }
    return allItems.map(mapBackendProduct);
  },

  async getProductPriceHistory(
    productId: string,
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<Product['priceHistory']> {
    const res = await apiRequest<{
      product_id: number;
      total_points: number;
      history: {
        platform: string;
        price: number;
        currency: string;
        collected_at: string;
      }[];
    }>(`/prices/history/${encodeURIComponent(productId)}`, undefined, baseUrl);

    const byDate = new Map<string, Product['priceHistory'][number]>();
    for (const point of res.history) {
      const dateKey = point.collected_at.slice(0, 10);
      const existing = byDate.get(dateKey) ?? { date: dateKey, currency: point.currency };
      existing[point.platform] = point.price;
      byDate.set(dateKey, existing);
    }
    return Array.from(byDate.values()).sort((a, b) => a.date.localeCompare(b.date));
  },

  async getComparisons(baseUrl = DEFAULT_API_CONFIG.baseUrl): Promise<PriceComparisonEntry[]> {
    const rows = await apiRequest<BackendComparisonOut[]>('/comparison', undefined, baseUrl);
    return rows.map((row) => ({
      id: String(row.product_id),
      modelRef: row.model_ref,
      productName: row.product_name,
      brand: row.brand,
      category: mapCategory(row.category),
      variantLabel: row.model_ref,
      specsSummary: `${row.brand} · ${row.category}`,
      currency: row.currency ?? row.offers[0]?.currency ?? 'MAD',
      comparable: row.comparable ?? true,
      coherenceWarnings: row.coherence_warnings ?? [],
      offers: row.offers.map((o) => ({
        platform: normalizePlatform(o.platform),
        seller: o.seller_name,
        price: o.price,
        previousPrice: o.previous_price ?? undefined,
        currency: o.currency,
        availability:
          o.availability === 'in_stock' || o.availability === 'out_of_stock'
            ? o.availability
            : 'unverified',
        verifiedMatch: o.verification_status !== 'unverified',
        source: o.source ?? 'manual',
        sourceUrl: o.source_url ?? null,
        verificationStatus: o.verification_status ?? 'verified',
        lastCollectedAt: o.collected_at,
        productUrlLabel: o.seller_name,
      })),
      minPrice: row.min_price ?? 0,
      maxPrice: row.max_price ?? 0,
      spreadAmount: row.spread_amount ?? 0,
      spreadPct: row.spread_pct ?? 0,
      cheapestPlatform: normalizePlatform(row.cheapest_platform),
      lastCollectedAt: row.last_collected_at ?? new Date().toISOString(),
    }));
  },

  async getCompetitors(baseUrl = DEFAULT_API_CONFIG.baseUrl): Promise<CompetitorProfile[]> {
    const rows = await apiRequest<BackendCompetitorOut[]>('/competitors', undefined, baseUrl);
    return rows.map((c) => ({
      id: String(c.seller_id),
      sellerName: c.seller_name,
      platform: normalizePlatform(c.platform),
      websiteUrl: c.website_url,
      productsTracked: c.products_tracked,
      avgPriceMad: c.avg_price,
      currency: c.currency ?? null,
      priceIndexVsMarket: c.price_index_vs_market,
      avgRating: c.avg_rating,
      totalReviews: c.total_reviews,
      topCategories: c.top_categories,
      stockReliabilityPct: c.stock_reliability_pct,
      avgPriceGapPct: Number((c.price_index_vs_market - 100).toFixed(1)),
      positioning:
        c.price_index_vs_market < 96
          ? 'Leader Prix'
          : c.price_index_vs_market < 100
            ? 'Compétitif'
            : c.price_index_vs_market <= 104
              ? 'Milieu de Gamme'
              : 'Premium',
    }));
  },

  async getReviews(baseUrl = DEFAULT_API_CONFIG.baseUrl): Promise<CustomerReview[]> {
    const firstPage = await apiRequest<BackendPaginated<BackendReviewOut>>(
      '/reviews?page=1&page_size=100',
      undefined,
      baseUrl
    );
    const allItems = [...firstPage.items];
    const maxPages = Math.min(firstPage.total_pages, 10);
    if (maxPages > 1) {
      const restPages = await Promise.all(
        Array.from({ length: maxPages - 1 }, (_, i) =>
          apiRequest<BackendPaginated<BackendReviewOut>>(
            `/reviews?page=${i + 2}&page_size=100`,
            undefined,
            baseUrl
          )
        )
      );
      for (const p of restPages) {
        allItems.push(...p.items);
      }
    }
    return allItems.map((r) => ({
      id: String(r.id),
      productId: String(r.product_id),
      productName: r.product_name,
      platform: normalizePlatform(r.platform),
      author: r.author?.trim() || 'Acheteur',
      rating: Math.min(5, Math.max(1, r.rating)) as 1 | 2 | 3 | 4 | 5,
      title: `${r.product_name} (${r.rating}/5)`,
      text: r.review_text,
      date: r.review_date,
      sourceLabel: r.seller_name,
      source: r.source ?? 'manual',
      sourceUrl: r.source_url ?? null,
      verificationStatus: r.verification_status ?? 'verified',
      verifiedPurchase: r.verification_status === 'verified',
    }));
  },

  async getLiveScrapingSources(
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<LiveDataSourceItem[]> {
    const rows = await apiRequest<
      {
        id: string;
        name: string;
        platform: string;
        base_url: string;
        automation_policy: string;
        scraper_mode: string;
        is_executable: boolean;
        connection_status: string;
        last_collected_at: string | null;
        products_scraped: number;
        last_job_status: string | null;
        notes: string;
      }[]
    >('/scraping/sources', undefined, baseUrl);

    return rows.map((r) => ({
      id: r.id,
      name: r.name,
      platform: r.platform,
      baseUrl: r.base_url,
      automationPolicy: r.automation_policy,
      scraperMode: r.scraper_mode,
      isExecutable: r.is_executable,
      connectionStatus: r.connection_status,
      lastCollectedAt: r.last_collected_at,
      productsScraped: r.products_scraped,
      lastJobStatus: r.last_job_status,
      notes: r.notes,
    }));
  },

  async getLiveScrapingJobs(
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<ScrapingJobRecord[]> {
    const rows = await apiRequest<
      {
        id: number;
        source: string;
        status: string;
        started_at: string;
        finished_at: string | null;
        products_collected: number;
        errors: string | null;
      }[]
    >('/scraping/jobs', undefined, baseUrl);

    return rows.map((j) => ({
      id: j.id,
      source: j.source,
      status: j.status,
      startedAt: j.started_at,
      finishedAt: j.finished_at,
      productsCollected: j.products_collected,
      errors: j.errors,
    }));
  },

  async triggerLiveScrapingJob(
    source: 'amazon' | 'jumia' | 'ultrapc' | 'authorized_catalog',
    apiKey: string,
    maxPages = 1,
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<ScrapingJobRecord> {
    const j = await apiRequest<{
      id: number;
      source: string;
      status: string;
      started_at: string;
      finished_at: string | null;
      products_collected: number;
      errors: string | null;
    }>(
      '/scraping/jobs',
      {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${apiKey}`,
        },
        body: JSON.stringify({ source, max_pages: maxPages }),
      },
      baseUrl,
      60000
    );

    return {
      id: j.id,
      source: j.source,
      status: j.status,
      startedAt: j.started_at,
      finishedAt: j.finished_at,
      productsCollected: j.products_collected,
      errors: j.errors,
    };
  },

  async getMarketTrends(
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<import('../types').MarketTrendsLiveResponse> {
    return apiRequest<import('../types').MarketTrendsLiveResponse>(
      '/statistics/market-trends',
      undefined,
      baseUrl
    );
  },

  async getMlStatus(
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<import('../types').MlStatusResponse> {
    return apiRequest<import('../types').MlStatusResponse>('/ml/status', undefined, baseUrl);
  },

  async getMlDataQuality(
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<import('../types').MlDataQualityResponse> {
    return apiRequest<import('../types').MlDataQualityResponse>(
      '/ml/data-quality',
      undefined,
      baseUrl
    );
  },

  async getMlOverview(
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<import('../types').MlOverviewResponse> {
    return apiRequest<import('../types').MlOverviewResponse>('/ml/overview', undefined, baseUrl);
  },

  async getMlSentimentOverview(
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<import('../types').MlSentimentOverviewResponse> {
    return apiRequest<import('../types').MlSentimentOverviewResponse>(
      '/ml/sentiment/overview',
      undefined,
      baseUrl
    );
  },

  async predictSentiment(
    text: string,
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<import('../types').MlSentimentPredictResponse> {
    return apiRequest<import('../types').MlSentimentPredictResponse>(
      '/ml/sentiment/predict',
      {
        method: 'POST',
        body: JSON.stringify({ text }),
      },
      baseUrl
    );
  },

  async getMlClustering(
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<import('../types').MlClusteringResponse> {
    return apiRequest<import('../types').MlClusteringResponse>(
      '/ml/clustering',
      undefined,
      baseUrl
    );
  },

  async getMlAnomalies(
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<import('../types').MlAnomaliesResponse> {
    return apiRequest<import('../types').MlAnomaliesResponse>('/ml/anomalies', undefined, baseUrl);
  },

  async getMlForecast(
    productId: string | number,
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<import('../types').MlForecastResponse> {
    return apiRequest<import('../types').MlForecastResponse>(
      `/ml/forecast/${productId}`,
      undefined,
      baseUrl
    );
  },

  async getMlRecommendations(
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<import('../types').MlRecommendationsListResponse> {
    return apiRequest<import('../types').MlRecommendationsListResponse>(
      '/ml/recommendations',
      undefined,
      baseUrl
    );
  },

  async getMlRecommendation(
    productId: string | number,
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<import('../types').MlRecommendationItem> {
    return apiRequest<import('../types').MlRecommendationItem>(
      `/ml/recommendations/${productId}`,
      undefined,
      baseUrl
    );
  },

  async trainMlModels(
    apiKey: string,
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<import('../types').MlTrainResponse> {
    return apiRequest<import('../types').MlTrainResponse>(
      '/ml/train',
      {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${apiKey}`,
        },
      },
      baseUrl,
      30000
    );
  },

  async getReportPreview(
    payload: ReportFilterPayload,
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<ReportPreviewData> {
    return apiRequest<ReportPreviewData>(
      '/reports/preview',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
      baseUrl
    );
  },

  async downloadReportPdf(
    payload: ReportFilterPayload,
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<{ blob: Blob; filename?: string }> {
    return apiBlobRequest(
      '/reports/pdf',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
      baseUrl,
      90000
    );
  },

  async downloadReportExcel(
    payload: ReportFilterPayload,
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<{ blob: Blob; filename?: string }> {
    return apiBlobRequest(
      '/reports/excel',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
      baseUrl,
      90000
    );
  },
};

export interface ReportFilterPayload {
  title?: string;
  period?: 'all' | '7d' | '30d' | '90d' | 'custom';
  start_date?: string | null;
  end_date?: string | null;
  source?: string;
  category?: string;
  sections?: string[];
}

export interface ReportPreviewData {
  title: string;
  generated_at: string;
  period_label: string;
  source_filter: string;
  category_filter: string;
  total_products: number;
  total_prices: number;
  total_sellers: number;
  total_reviews: number;
  active_sources: number;
  detected_anomalies: number;
  forecasts_available: number;
  clusters_available: number;
  recommendations_available: number;
  categories_covered: string[];
  sections_selected: string[];
  sample_products: Array<{
    id: number;
    name: string;
    brand: string;
    category: string;
    price: number | null;
    currency: string;
    seller: string;
    source: string;
    collected_at: string;
  }>;
}
