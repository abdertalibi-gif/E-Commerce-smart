import type {
  CompetitorProfile,
  CustomerReview,
  DateRangeOption,
  LiveDataSourceItem,
  PlatformName,
  PriceComparisonEntry,
  Product,
  ScrapingEventType,
  ScrapingJobDetailRecord,
  ScrapingJobEventRecord,
  ScrapingJobRecord,
  ScrapingProgressInfo,
} from '../types';
import { apiBlobRequest, apiRequest, DEFAULT_API_CONFIG, normalizeBackendApiUrl } from './apiClient';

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
  currency: string | null;
  platform: string | null;
  seller_name: string | null;
  availability: string;
  verification_status?: string;
  avg_rating: number | null;
  review_count: number;
  price_history_count?: number;
  price_history_dates?: number;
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
  avg_price: number | null;
  currency?: string | null;
  price_index_vs_market: number | null;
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

interface BackendScrapingProgressOut {
  current?: number;
  total?: number | null;
  measurable?: boolean;
  pct?: number | null;
}

interface BackendScrapingEventOut {
  seq: number;
  event: string;
  job_id: number;
  source: string;
  status: string;
  monitor_status: string;
  timestamp: string;
  activity: string;
  counters?: Record<string, number>;
  progress?: BackendScrapingProgressOut;
  data?: Record<string, unknown>;
}

interface BackendScrapingJobOut {
  id: number;
  source: string;
  status: string;
  monitor_status?: string;
  started_at: string;
  finished_at: string | null;
  duration_seconds?: number | null;
  elapsed_seconds?: number | null;
  heartbeat_at?: string | null;
  last_checked_at?: string | null;
  products_collected: number;
  products_examined?: number | null;
  prices_detected?: number | null;
  price_changes?: number | null;
  prices_unchanged?: number | null;
  rejected_count?: number | null;
  verification_writes?: number | null;
  pages_visited?: number | null;
  error_count?: number | null;
  errors: string | null;
  current_activity?: string | null;
  progress?: BackendScrapingProgressOut | null;
}

function mapProgressInfo(raw?: BackendScrapingProgressOut | null): ScrapingProgressInfo | null {
  if (!raw) return null;
  return {
    current: Number(raw.current ?? 0),
    total: raw.total ?? null,
    measurable: Boolean(raw.measurable),
    pct: raw.pct ?? null,
  };
}

export function mapBackendScrapingEvent(ev: BackendScrapingEventOut): ScrapingJobEventRecord {
  const c = ev.counters ?? {};
  return {
    seq: ev.seq,
    event: ev.event as ScrapingEventType,
    jobId: ev.job_id,
    source: ev.source,
    status: ev.status,
    monitorStatus: ev.monitor_status,
    timestamp: ev.timestamp,
    activity: ev.activity,
    counters: {
      products_examined: Number(c.products_examined ?? 0),
      prices_detected: Number(c.prices_detected ?? 0),
      price_changes: Number(c.price_changes ?? 0),
      prices_unchanged: Number(c.prices_unchanged ?? 0),
      rejected_count: Number(c.rejected_count ?? 0),
      verification_writes: Number(c.verification_writes ?? 0),
      pages_visited: Number(c.pages_visited ?? 0),
    },
    progress: mapProgressInfo(ev.progress) ?? {
      current: 0,
      total: null,
      measurable: false,
      pct: null,
    },
    data: ev.data ?? {},
  };
}

function mapBackendScrapingJob(j: BackendScrapingJobOut): ScrapingJobRecord {
  return {
    id: j.id,
    source: j.source,
    status: j.status,
    monitorStatus: j.monitor_status,
    startedAt: j.started_at,
    finishedAt: j.finished_at,
    durationSeconds: j.duration_seconds ?? null,
    elapsedSeconds: j.elapsed_seconds ?? j.duration_seconds ?? null,
    heartbeatAt: j.heartbeat_at ?? null,
    lastCheckedAt: j.last_checked_at ?? null,
    productsCollected: j.products_collected,
    productsExamined: j.products_examined ?? null,
    pricesDetected: j.prices_detected ?? null,
    priceChanges: j.price_changes ?? null,
    pricesUnchanged: j.prices_unchanged ?? null,
    rejectedCount: j.rejected_count ?? null,
    verificationWrites: j.verification_writes ?? 0,
    pagesVisited: j.pages_visited ?? 0,
    errorCount: j.error_count ?? null,
    errors: j.errors,
    currentActivity: j.current_activity ?? null,
    progress: mapProgressInfo(j.progress),
  };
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
  auth_required?: boolean;
  timestamp: string;
}

export function getDatabaseSourceLabel(database: BackendDatabaseHealth): string {
  if (!database.connected) return 'Base de données non connectée';
  if (database.dialect === 'memory') {
    return 'Dataset Engine (Mémoire runtime)';
  }
  if (database.dialect !== 'postgresql') {
    return `Base de données (${database.dialect})`;
  }
  return database.provider === 'neon' ? 'Neon PostgreSQL' : 'PostgreSQL';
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
    currency: item.currency ?? undefined,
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
    seller: item.seller_name ?? 'Vendeur non renseigné',
    currentPrice: item.latest_price,
    previousPrice: item.previous_price ?? undefined,
    currency: item.currency ?? undefined,
    rating: item.avg_rating,
    reviewCount: item.review_count,
    collectedAt: item.last_collected_at ?? item.created_at,
    imageUrl: item.image_url ?? undefined,
    fallbackIcon: 'laptop',
    specs: item.description ? [item.description] : [],
    availability:
      item.availability === 'in_stock' ||
      item.availability === 'low_stock' ||
      item.availability === 'out_of_stock'
        ? item.availability
        : 'unverified',
    source: item.source ?? 'manual',
    sourceUrl: item.source_url ?? null,
    verificationStatus: item.verification_status ?? 'unverified',
    historyCount: item.price_history_count ?? 0,
    historyDateCount: item.price_history_dates ?? 0,
    priceHistory: item.latest_price !== null ? [point] : [],
  };
}

export const intelligenceService = {
  async checkBackendHealth(baseUrl = DEFAULT_API_CONFIG.baseUrl): Promise<BackendHealthOut> {
    return apiRequest<BackendHealthOut>('/health', undefined, baseUrl);
  },

  async getDashboardSummary(
    range: DateRangeOption,
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<DashboardSummary> {
    const periodParam = encodeURIComponent(range || 'all');
    const [stats, health] = await Promise.all([
      apiRequest<BackendOverviewOut>(`/statistics/overview?period=${periodParam}`, undefined, baseUrl),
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
      currency: row.currency ?? row.offers[0]?.currency ?? undefined,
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
      minPrice: row.min_price ?? null,
      maxPrice: row.max_price ?? null,
      spreadAmount: row.spread_amount ?? null,
      spreadPct: row.spread_pct ?? null,
      cheapestPlatform: normalizePlatform(row.cheapest_platform),
      lastCollectedAt: row.last_collected_at ?? null,
    }));
  },

  async getCompetitors(baseUrl = DEFAULT_API_CONFIG.baseUrl): Promise<CompetitorProfile[]> {
    const rows = await apiRequest<BackendCompetitorOut[]>('/competitors', undefined, baseUrl);
    return rows.map((c) => {
      const idx = c.price_index_vs_market;
      return {
        id: String(c.seller_id),
        sellerName: c.seller_name,
        platform: normalizePlatform(c.platform),
        websiteUrl: c.website_url,
        productsTracked: c.products_tracked,
        avgPriceMad: c.avg_price,
        currency: c.currency ?? null,
        priceIndexVsMarket: idx,
        avgRating: c.avg_rating,
        totalReviews: c.total_reviews,
        topCategories: c.top_categories,
        stockReliabilityPct: c.stock_reliability_pct,
        avgPriceGapPct: idx !== null ? Number((idx - 100).toFixed(1)) : null,
        positioning:
          idx === null
            ? 'Non disponible'
            : idx < 96
              ? 'Leader Prix'
              : idx < 100
                ? 'Compétitif'
                : idx <= 104
                  ? 'Milieu de Gamme'
                  : 'Premium',
      };
    });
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
        enabled?: boolean;
        connection_status: string;
        monitor_status?: string;
        interval_seconds?: number;
        last_collected_at: string | null;
        last_checked_at?: string | null;
        last_changed_at?: string | null;
        next_run_at?: string | null;
        stale?: boolean;
        data_age_seconds?: number | null;
        products_scraped: number;
        products_examined?: number;
        prices_changed?: number;
        prices_unchanged?: number;
        rejected_count?: number;
        error_count?: number;
        duration_seconds?: number | null;
        last_job_status: string | null;
        active_job_id?: number | null;
        heartbeat_at?: string | null;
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
      enabled: r.enabled,
      connectionStatus: r.connection_status,
      monitorStatus: r.monitor_status,
      intervalSeconds: r.interval_seconds,
      lastCollectedAt: r.last_collected_at,
      lastCheckedAt: r.last_checked_at ?? r.last_collected_at,
      lastChangedAt: r.last_changed_at ?? null,
      nextRunAt: r.next_run_at ?? null,
      stale: r.stale ?? false,
      dataAgeSeconds: r.data_age_seconds ?? null,
      productsScraped: r.products_scraped,
      productsExamined: r.products_examined ?? r.products_scraped,
      pricesChanged: r.prices_changed ?? 0,
      pricesUnchanged: r.prices_unchanged ?? 0,
      rejectedCount: r.rejected_count ?? 0,
      errorCount: r.error_count ?? 0,
      durationSeconds: r.duration_seconds ?? null,
      lastJobStatus: r.last_job_status,
      activeJobId: r.active_job_id ?? null,
      heartbeatAt: r.heartbeat_at ?? null,
      notes: r.notes,
    }));
  },

  async getLiveScrapingJobs(
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<ScrapingJobRecord[]> {
    const rows = await apiRequest<BackendScrapingJobOut[]>('/scraping/jobs', undefined, baseUrl);
    return rows.map(mapBackendScrapingJob);
  },

  async getActiveScrapingJobs(
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<ScrapingJobRecord[]> {
    const rows = await apiRequest<BackendScrapingJobOut[]>(
      '/scraping/jobs/active',
      undefined,
      baseUrl
    );
    return rows.map(mapBackendScrapingJob);
  },

  async getScrapingJobDetail(
    jobId: number,
    afterSeq = 0,
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<ScrapingJobDetailRecord> {
    const raw = await apiRequest<
      BackendScrapingJobOut & {
        last_seq?: number;
        events?: BackendScrapingEventOut[];
      }
    >(`/scraping/jobs/${encodeURIComponent(String(jobId))}?after_seq=${Math.max(0, afterSeq)}`, undefined, baseUrl);
    return {
      ...mapBackendScrapingJob(raw),
      lastSeq: raw.last_seq ?? 0,
      events: (raw.events ?? []).map(mapBackendScrapingEvent),
    };
  },

  buildScrapingEventsUrl(
    jobId: number,
    afterSeq = 0,
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): string {
    const cleanBase = normalizeBackendApiUrl(baseUrl);
    const qs = afterSeq > 0 ? `?after_seq=${Math.max(0, afterSeq)}` : '';
    return `${cleanBase}/scraping/jobs/${encodeURIComponent(String(jobId))}/events${qs}`;
  },

  async getScrapingNextRuns(
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<import('../types').ScrapingNextRunItem[]> {
    const rows = await apiRequest<
      {
        source: string;
        enabled: boolean;
        monitor_status: string;
        interval_seconds: number;
        timezone: string;
        next_run_at: string | null;
        last_run_at: string | null;
        reason?: string | null;
      }[]
    >('/scraping/next-runs', undefined, baseUrl);

    return rows.map((r) => ({
      source: r.source,
      enabled: r.enabled,
      monitorStatus: r.monitor_status,
      intervalSeconds: r.interval_seconds,
      timezone: r.timezone,
      nextRunAt: r.next_run_at,
      lastRunAt: r.last_run_at,
      reason: r.reason ?? null,
    }));
  },

  async getDashboardRefreshStatus(
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<import('../types').DashboardRefreshStatus> {
    const r = await apiRequest<{
      server_time: string;
      scheduler_running: boolean;
      scrape_interval_seconds: number;
      recommended_poll_seconds: number;
      last_collection_at: string | null;
      last_successful_collection_at?: string | null;
      last_job_finished_at?: string | null;
      last_price_change_at: string | null;
      next_scheduled_run_at: string | null;
      active_sources_count: number;
      unavailable_sources_count: number;
      blocked_sources_count: number;
      disabled_sources_count: number;
      products_verified_count: number;
      prices_changed_count: number;
      prices_unchanged_count: number;
      collection_errors_count: number;
      rejected_records_count: number;
      stale_observations_count: number;
      stale_products_count?: number;
      stale_threshold_hours: number;
      verification_persistence_enabled?: boolean;
      watchdog_running?: boolean;
      sources: {
        id: string;
        name: string;
        platform: string;
        base_url: string;
        automation_policy: string;
        scraper_mode: string;
        is_executable: boolean;
        enabled?: boolean;
        connection_status: string;
        monitor_status?: string;
        interval_seconds?: number;
        last_collected_at: string | null;
        last_checked_at?: string | null;
        last_changed_at?: string | null;
        next_run_at?: string | null;
        stale?: boolean;
        data_age_seconds?: number | null;
        products_scraped: number;
        products_examined?: number;
        prices_changed?: number;
        prices_unchanged?: number;
        rejected_count?: number;
        error_count?: number;
        duration_seconds?: number | null;
        last_job_status: string | null;
        last_started_at?: string | null;
        last_finished_at?: string | null;
        last_success_at?: string | null;
        active_job_id?: number | null;
        heartbeat_at?: string | null;
        notes: string;
      }[];
    }>('/dashboard/refresh-status', undefined, baseUrl);

    return {
      serverTime: r.server_time,
      schedulerRunning: r.scheduler_running,
      scrapeIntervalSeconds: r.scrape_interval_seconds,
      recommendedPollSeconds: r.recommended_poll_seconds,
      lastCollectionAt: r.last_collection_at,
      lastSuccessfulCollectionAt: r.last_successful_collection_at ?? null,
      lastJobFinishedAt: r.last_job_finished_at ?? null,
      lastPriceChangeAt: r.last_price_change_at,
      nextScheduledRunAt: r.next_scheduled_run_at,
      activeSourcesCount: r.active_sources_count,
      unavailableSourcesCount: r.unavailable_sources_count,
      blockedSourcesCount: r.blocked_sources_count,
      disabledSourcesCount: r.disabled_sources_count,
      productsVerifiedCount: r.products_verified_count,
      pricesChangedCount: r.prices_changed_count,
      pricesUnchangedCount: r.prices_unchanged_count,
      collectionErrorsCount: r.collection_errors_count,
      rejectedRecordsCount: r.rejected_records_count,
      staleObservationsCount: r.stale_observations_count,
      staleProductsCount: r.stale_products_count ?? 0,
      staleThresholdHours: r.stale_threshold_hours,
      verificationPersistenceEnabled: r.verification_persistence_enabled ?? false,
      watchdogRunning: r.watchdog_running ?? false,
      sources: (r.sources ?? []).map((s) => ({
        id: s.id,
        name: s.name,
        platform: s.platform,
        baseUrl: s.base_url,
        automationPolicy: s.automation_policy,
        scraperMode: s.scraper_mode,
        isExecutable: s.is_executable,
        enabled: s.enabled,
        connectionStatus: s.connection_status,
        monitorStatus: s.monitor_status,
        intervalSeconds: s.interval_seconds,
        lastCollectedAt: s.last_collected_at,
        lastCheckedAt: s.last_checked_at ?? s.last_collected_at,
        lastChangedAt: s.last_changed_at ?? null,
        nextRunAt: s.next_run_at ?? null,
        stale: s.stale ?? false,
        dataAgeSeconds: s.data_age_seconds ?? null,
        productsScraped: s.products_scraped,
        productsExamined: s.products_examined ?? s.products_scraped,
        pricesChanged: s.prices_changed ?? 0,
        pricesUnchanged: s.prices_unchanged ?? 0,
        rejectedCount: s.rejected_count ?? 0,
        errorCount: s.error_count ?? 0,
        durationSeconds: s.duration_seconds ?? null,
        lastJobStatus: s.last_job_status,
        lastStartedAt: s.last_started_at ?? null,
        lastFinishedAt: s.last_finished_at ?? null,
        lastSuccessAt: s.last_success_at ?? null,
        activeJobId: s.active_job_id ?? null,
        heartbeatAt: s.heartbeat_at ?? null,
        notes: s.notes,
      })),
    };
  },

  async getLatestPrice(
    productId: string | number,
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<import('../types').LatestPriceInfo> {
    const r = await apiRequest<{
      product_id: number;
      product_name: string;
      model_ref: string;
      seller_id: number | null;
      seller_name: string | null;
      platform: string | null;
      current_price: number | null;
      previous_price: number | null;
      variation_amount: number | null;
      variation_pct: number | null;
      currency: string | null;
      availability: string;
      source: string;
      source_url: string | null;
      verification_status: string;
      price_observed_at: string | null;
      last_checked_at: string | null;
      last_changed_at: string | null;
      is_stale: boolean;
      data_age_seconds: number | null;
      observations_count: number;
    }>(`/products/${encodeURIComponent(String(productId))}/latest-price`, undefined, baseUrl);

    return {
      productId: r.product_id,
      productName: r.product_name,
      modelRef: r.model_ref,
      sellerId: r.seller_id,
      sellerName: r.seller_name,
      platform: r.platform,
      currentPrice: r.current_price,
      previousPrice: r.previous_price,
      variationAmount: r.variation_amount,
      variationPct: r.variation_pct,
      currency: r.currency,
      availability: r.availability,
      source: r.source,
      sourceUrl: r.source_url,
      verificationStatus: r.verification_status,
      priceObservedAt: r.price_observed_at,
      lastCheckedAt: r.last_checked_at,
      lastChangedAt: r.last_changed_at,
      isStale: r.is_stale,
      dataAgeSeconds: r.data_age_seconds,
      observationsCount: r.observations_count,
    };
  },

  async triggerLiveScrapingJob(
    source: 'amazon' | 'jumia',
    apiKey: string,
    maxPages = 1,
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<ScrapingJobRecord> {
    const trimmedKey = apiKey.trim();
    const headers: Record<string, string> = trimmedKey
      ? { Authorization: `Bearer ${trimmedKey}` }
      : {};
    const j = await apiRequest<BackendScrapingJobOut>(
      '/scraping/jobs',
      {
        method: 'POST',
        headers,
        body: JSON.stringify({ source, max_pages: maxPages }),
      },
      baseUrl,
      60000
    );

    return mapBackendScrapingJob(j);
  },

  async startLiveScrapingJob(
    source: 'amazon' | 'jumia',
    apiKey: string,
    maxPages = 1,
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<ScrapingJobRecord> {
    const trimmedKey = apiKey.trim();
    const headers: Record<string, string> = trimmedKey
      ? { Authorization: `Bearer ${trimmedKey}` }
      : {};
    const j = await apiRequest<BackendScrapingJobOut>(
      '/scraping/jobs/start',
      {
        method: 'POST',
        headers,
        body: JSON.stringify({ source, max_pages: maxPages }),
      },
      baseUrl,
      15000
    );

    return mapBackendScrapingJob(j);
  },

  async cancelScrapingJob(
    jobId: number,
    apiKey = '',
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<{ success: boolean; message: string }> {
    const trimmedKey = apiKey.trim();
    const headers: Record<string, string> = trimmedKey
      ? { Authorization: `Bearer ${trimmedKey}` }
      : {};
    return apiRequest<{ success: boolean; message: string }>(
      `/scraping/jobs/${jobId}/cancel`,
      { method: 'POST', headers },
      baseUrl
    );
  },

  async resetStaleScrapingJobs(
    apiKey = '',
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<{ success: boolean; reconciled_count: number }> {
    const trimmedKey = apiKey.trim();
    const headers: Record<string, string> = trimmedKey
      ? { Authorization: `Bearer ${trimmedKey}` }
      : {};
    return apiRequest<{ success: boolean; reconciled_count: number }>(
      '/scraping/jobs/reset-stale',
      { method: 'POST', headers },
      baseUrl
    );
  },

  async extractProductByUrl(
    url: string,
    apiKey = '',
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<{
    job_id: number;
    status: string;
    products_collected: number;
    prices_detected: number;
    price_changes: number;
    errors: string | null;
    product: Product | null;
    message: string;
  }> {
    const trimmedKey = apiKey.trim();
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      ...(trimmedKey ? { Authorization: `Bearer ${trimmedKey}` } : {}),
    };
    const res = await apiRequest<{
      job_id: number;
      status: string;
      products_collected: number;
      prices_detected: number;
      price_changes: number;
      errors: string | null;
      product: BackendProductOut | null;
      message: string;
    }>(
      '/scraping/extract-product',
      {
        method: 'POST',
        headers,
        body: JSON.stringify({ url }),
      },
      baseUrl,
      25000
    );

    return {
      job_id: res.job_id,
      status: res.status,
      products_collected: res.products_collected,
      prices_detected: res.prices_detected,
      price_changes: res.price_changes,
      errors: res.errors,
      product: res.product ? mapBackendProduct(res.product) : null,
      message: res.message,
    };
  },

  async importAmazonSnapshot(
    payload: {
      content: string;
      format?: 'auto' | 'html' | 'json' | 'csv';
      filename?: string;
      websiteUrl?: string;
    },
    apiKey = '',
    baseUrl = DEFAULT_API_CONFIG.baseUrl
  ): Promise<ScrapingJobRecord> {
    const trimmedKey = apiKey.trim();
    const headers: Record<string, string> = trimmedKey
      ? { Authorization: `Bearer ${trimmedKey}` }
      : {};
    const j = await apiRequest<BackendScrapingJobOut>(
      '/scraping/import/amazon',
      {
        method: 'POST',
        headers,
        body: JSON.stringify({
          content: payload.content,
          format: payload.format ?? 'auto',
          filename: payload.filename,
          website_url: payload.websiteUrl,
        }),
      },
      baseUrl,
      60000
    );
    return mapBackendScrapingJob(j);
  },

  async getMarketTrends(
    baseUrl = DEFAULT_API_CONFIG.baseUrl,
    period: DateRangeOption | 'all' = 'all'
  ): Promise<import('../types').MarketTrendsLiveResponse> {
    return apiRequest<import('../types').MarketTrendsLiveResponse>(
      `/statistics/market-trends?period=${encodeURIComponent(period)}`,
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
    const trimmedKey = apiKey.trim();
    const headers: Record<string, string> = trimmedKey
      ? { Authorization: `Bearer ${trimmedKey}` }
      : {};
    return apiRequest<import('../types').MlTrainResponse>(
      '/ml/train',
      {
        method: 'POST',
        headers,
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
