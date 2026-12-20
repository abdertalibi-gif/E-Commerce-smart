export type PageId =
  | 'overview'
  | 'products'
  | 'comparison'
  | 'competitors'
  | 'trends'
  | 'reviews'
  | 'sentiment'
  | 'ai-insights'
  | 'monitoring'
  | 'sources'
  | 'quality'
  | 'reports'
  | 'settings';

export type ThemeMode = 'dark' | 'light';
export type Language = 'fr' | 'en';
export type Currency = 'MAD' | 'EUR' | 'USD';
export type DateRangeOption = '7d' | '30d' | '90d' | '12m';
export type PlatformName = string;

export type AvailabilityStatus = 'in_stock' | 'low_stock' | 'out_of_stock' | 'unverified';

export interface PriceHistoryPoint {
  date: string;
  currency?: string;
  amazon?: number;
  jumia?: number;
  fnac?: number;
  cdiscount?: number;
  [platformKey: string]: string | number | undefined;
}

export interface Product {
  id: string;
  sku: string;
  modelRef: string;
  name: string;
  brand: string;
  category: string;
  platform: PlatformName;
  seller: string;
  // Null means "no verified price observed yet" — never display 0 as a price.
  currentPrice: number | null;
  previousPrice?: number;
  currency?: string;
  rating: number | null;
  reviewCount: number;
  collectedAt: string;
  imageUrl?: string;
  fallbackIcon: 'headphones' | 'smartphone' | 'laptop' | 'watch' | 'coffee' | 'monitor';
  specs: string[];
  availability: AvailabilityStatus;
  source?: string;
  sourceUrl?: string | null;
  verificationStatus?: string;
  historyCount?: number;
  historyDateCount?: number;
  priceHistory: PriceHistoryPoint[];
}

export interface PlatformOffer {
  platform: PlatformName;
  seller: string;
  price: number;
  previousPrice?: number;
  currency?: string;
  availability: AvailabilityStatus;
  verifiedMatch: boolean;
  source?: string;
  sourceUrl?: string | null;
  verificationStatus?: string;
  lastCollectedAt: string;
  productUrlLabel: string;
}

export interface PriceComparisonEntry {
  id: string;
  modelRef: string;
  productName: string;
  brand: string;
  category: string;
  variantLabel: string;
  specsSummary: string;
  currency?: string;
  comparable?: boolean;
  coherenceWarnings?: string[];
  offers: PlatformOffer[];
  minPrice: number | null;
  maxPrice: number | null;
  spreadAmount: number | null;
  spreadPct: number | null;
  cheapestPlatform: PlatformName;
  lastCollectedAt: string | null;
}

export interface CompetitorProfile {
  id: string;
  sellerName: string;
  platform: PlatformName;
  websiteUrl?: string;
  productsTracked: number;
  avgPriceMad: number | null;
  currency?: string | null;
  priceIndexVsMarket: number | null; // 100 = market average on matched basket
  avgRating: number | null;
  totalReviews: number;
  topCategories: string[];
  stockReliabilityPct: number | null;
  avgPriceGapPct: number | null;
  positioning: 'Leader Prix' | 'Compétitif' | 'Milieu de Gamme' | 'Premium' | 'Non disponible';
}

export type SentimentPolarity = 'positive' | 'neutral' | 'negative';

export interface CustomerReview {
  id: string;
  productId: string;
  productName: string;
  platform: PlatformName;
  author: string;
  rating: 1 | 2 | 3 | 4 | 5;
  title: string;
  text: string;
  date: string;
  sourceLabel: string;
  source?: string;
  sourceUrl?: string | null;
  verificationStatus?: string;
  verifiedPurchase: boolean;
  sentimentLabel?: SentimentPolarity;
}

export interface NotificationItem {
  id: string;
  title: string;
  description: string;
  timestamp: string;
  read: boolean;
  severity: 'info' | 'warning' | 'success';
  targetPage: PageId;
}

export type ScrapingEventType =
  | 'job_created'
  | 'job_started'
  | 'page_visited'
  | 'product_examined'
  | 'price_detected'
  | 'price_changed'
  | 'observation_persisted'
  | 'warning'
  | 'error'
  | 'job_completed';

export interface ScrapingJobCounters {
  products_examined: number;
  prices_detected: number;
  price_changes: number;
  prices_unchanged: number;
  rejected_count: number;
  verification_writes: number;
  pages_visited: number;
}

export interface ScrapingProgressInfo {
  current: number;
  total: number | null;
  measurable: boolean;
  pct: number | null;
}

export interface ScrapingJobEventRecord {
  seq: number;
  event: ScrapingEventType;
  jobId: number;
  source: string;
  status: string;
  monitorStatus: string;
  timestamp: string;
  activity: string;
  counters: ScrapingJobCounters;
  progress: ScrapingProgressInfo;
  data: Record<string, unknown>;
}

export interface ScrapingJobRecord {
  id: number;
  source: string;
  status: string;
  monitorStatus?: string;
  startedAt: string;
  finishedAt: string | null;
  durationSeconds?: number | null;
  elapsedSeconds?: number | null;
  heartbeatAt?: string | null;
  lastCheckedAt?: string | null;
  productsCollected: number;
  productsExamined?: number | null;
  pricesDetected?: number | null;
  priceChanges?: number | null;
  pricesUnchanged?: number | null;
  rejectedCount?: number | null;
  verificationWrites?: number | null;
  pagesVisited?: number | null;
  errorCount?: number | null;
  errors: string | null;
  currentActivity?: string | null;
  progress?: ScrapingProgressInfo | null;
}

export interface ScrapingJobDetailRecord extends ScrapingJobRecord {
  lastSeq: number;
  events: ScrapingJobEventRecord[];
}

export interface LiveDataSourceItem {
  id: string;
  name: string;
  platform: string;
  baseUrl: string;
  automationPolicy: string;
  scraperMode: string;
  isExecutable: boolean;
  enabled?: boolean;
  connectionStatus: string;
  monitorStatus?: string;
  intervalSeconds?: number;
  lastCollectedAt: string | null;
  lastCheckedAt?: string | null;
  lastChangedAt?: string | null;
  nextRunAt?: string | null;
  lastAttemptAt?: string | null;
  lastAttemptStatus?: string | null;
  lastErrorCode?: string | null;
  lastErrorMessage?: string | null;
  schedulerStatus?: string;
  stale?: boolean;
  dataAgeSeconds?: number | null;
  productsScraped: number;
  productsExamined?: number;
  pricesChanged?: number;
  pricesUnchanged?: number;
  rejectedCount?: number;
  errorCount?: number;
  durationSeconds?: number | null;
  lastJobStatus: string | null;
  lastStartedAt?: string | null;
  lastFinishedAt?: string | null;
  lastSuccessAt?: string | null;
  activeJobId?: number | null;
  heartbeatAt?: string | null;
  notes: string;
}

export interface ScrapingNextRunItem {
  source: string;
  enabled: boolean;
  monitorStatus: string;
  intervalSeconds: number;
  timezone: string;
  nextRunAt: string | null;
  lastRunAt: string | null;
  reason?: string | null;
}

export interface DashboardRefreshStatus {
  serverTime: string;
  schedulerRunning: boolean;
  scrapeIntervalSeconds: number;
  recommendedPollSeconds: number;
  lastCollectionAt: string | null;
  lastSuccessfulCollectionAt?: string | null;
  lastJobFinishedAt?: string | null;
  lastPriceChangeAt: string | null;
  nextScheduledRunAt: string | null;
  activeSourcesCount: number;
  unavailableSourcesCount: number;
  blockedSourcesCount: number;
  disabledSourcesCount: number;
  productsVerifiedCount: number;
  pricesChangedCount: number;
  pricesUnchangedCount: number;
  collectionErrorsCount: number;
  rejectedRecordsCount: number;
  staleObservationsCount: number;
  staleProductsCount?: number;
  staleThresholdHours: number;
  verificationPersistenceEnabled?: boolean;
  watchdogRunning?: boolean;
  sources: LiveDataSourceItem[];
}

export interface LatestPriceInfo {
  productId: number;
  productName: string;
  modelRef: string;
  sellerId: number | null;
  sellerName: string | null;
  platform: string | null;
  currentPrice: number | null;
  previousPrice: number | null;
  variationAmount: number | null;
  variationPct: number | null;
  currency: string | null;
  availability: string;
  source: string;
  sourceUrl: string | null;
  verificationStatus: string;
  priceObservedAt: string | null;
  lastCheckedAt: string | null;
  lastChangedAt: string | null;
  isStale: boolean;
  dataAgeSeconds: number | null;
  observationsCount: number;
}

export interface AppPreferences {
  backendApiUrl: string;
  defaultCurrency: Currency;
  scrapingIntervalHours: number;
  refreshIntervalSec?: number;
  emailAlertsEnabled: boolean;
  autoCsvBom: boolean;
}

export type MlModelState = 'not_trained' | 'ready' | 'insufficient_data' | 'error' | 'failed';

export interface MlModelStatusEntry {
  state: MlModelState;
  artifact_ready?: boolean | null;
  eligible_series?: number;
  last_trained_at: string | null;
  metrics: Record<string, unknown> | null;
  message?: string | null;
}

export interface MlStatusResponse {
  status: string;
  last_updated_at: string | null;
  models: {
    sentiment: MlModelStatusEntry;
    clustering: MlModelStatusEntry;
    anomaly: MlModelStatusEntry;
    recommendations: MlModelStatusEntry;
    forecasting: MlModelStatusEntry;
  };
  data_readiness: {
    eda: boolean;
    sentiment_training: boolean;
    clustering: boolean;
    anomaly_detection: boolean;
    forecasting: boolean;
  };
  recent_training_runs: {
    id: number;
    model_type: string;
    status: string;
    trained_at: string;
    error_message: string | null;
  }[];
}

export interface MlDataQualityResponse {
  quality_score?: number;
  status_breakdown?: Record<string, number>;
  freshness_rules_days?: Record<string, number>;
  counts: {
    products: number;
    sellers: number;
    price_records: number;
    reviews: number;
    valid_reviews: number;
    forecast_eligible_series: number;
    unverified_prices?: number;
    unverified_reviews?: number;
    stale_observations?: number;
    missing_product_urls?: number;
    missing_price_urls?: number;
    duplicate_product_names?: number;
  };
  missing_product_names: number;
  duplicate_skus: number;
  invalid_prices: number;
  missing_currency: number;
  empty_review_texts: number;
  invalid_ratings: number;
  duplicate_reviews: number;
  currencies_present: Record<string, number>;
  multi_currency_detected: boolean;
  review_languages: Record<string, number>;
  readiness: {
    eda: boolean;
    sentiment_training: boolean;
    clustering: boolean;
    anomaly_detection: boolean;
    forecasting: boolean;
  };
  warnings: string[];
}

export interface MlOverviewResponse {
  eda_summary: {
    total_products: number;
    total_price_records: number;
    total_reviews: number;
    total_sellers: number;
    categories: Record<string, number>;
    brands: Record<string, number>;
    availability_distribution: Record<string, number>;
    price_summary: {
      currency?: string;
      count?: number;
      mean?: number;
      median?: number;
      min?: number;
      max?: number;
      std?: number;
    };
    price_by_currency: Record<
      string,
      { count: number; mean: number; median: number; min: number; max: number; std: number }
    >;
    price_by_platform: {
      platform: string;
      currency: string;
      count: number;
      mean_price: number;
      median_price: number;
    }[];
    price_by_category: {
      category: string;
      currency: string;
      count: number;
      mean_price: number;
      min_price: number;
      max_price: number;
    }[];
    temporal_variations: {
      products_with_changes: number;
      avg_abs_variation_pct: number | null;
    };
    review_rating_distribution: Record<string, number>;
    data_quality: MlDataQualityResponse;
  };
  anomalies_detected: number;
  products_clustered: number;
  recommendations_available: number;
  sentiment_predictions_stored: number;
  last_updated_at: string | null;
}

export interface MlSentimentEvaluationMetrics {
  labeling_method?: string;
  limitation_note?: string;
  total_annotated_samples?: number;
  train_samples?: number;
  test_samples?: number;
  accuracy?: number;
  precision_macro?: number;
  recall_macro?: number;
  f1_macro?: number;
  precision_weighted?: number;
  recall_weighted?: number;
  f1_weighted?: number;
  labels?: string[];
  confusion_matrix?: number[][];
  class_distribution?: Record<string, number>;
  language_distribution?: Record<string, number>;
}

export interface MlSentimentOverviewResponse {
  model_status: MlModelState;
  total_reviews: number;
  total_analyzed: number;
  positive: number;
  neutral: number;
  negative: number;
  positive_pct: number;
  neutral_pct: number;
  negative_pct: number;
  language_distribution: Record<string, number>;
  by_platform: {
    platform: string;
    positive: number;
    neutral: number;
    negative: number;
    total: number;
  }[];
  evaluation_metrics: MlSentimentEvaluationMetrics | null;
  last_trained_at: string | null;
  message?: string;
}

export interface MlSentimentPredictResponse {
  status: string;
  sentiment?: SentimentPolarity;
  confidence?: number;
  probabilities?: Record<string, number>;
  detected_language?: string;
  cleaned_text?: string;
  model_source?: string;
  message?: string;
}

export interface MlClusteringResponse {
  model_status: MlModelState;
  total_clustered: number;
  clusters: {
    product_id: number;
    product_name: string;
    category: string | null;
    cluster_id: number;
    cluster_label: string;
    distance_to_center: number;
  }[];
  metrics: {
    n_clusters?: number;
    currency?: string;
    silhouette_score?: number;
    usable_products?: number;
    selection_method?: string;
    k_candidates_scores?: Record<string, number>;
    cluster_distribution?: Record<string, number>;
  } | null;
  last_trained_at?: string;
  message?: string;
}

export interface MlAnomalyItem {
  id: number;
  product_id: number;
  product_name: string;
  observed_price: number;
  reference_price: number;
  absolute_gap: number;
  pct_gap: number;
  anomaly_score: number;
  method: string;
  date: string;
}

export interface MlAnomaliesResponse {
  model_status: MlModelState;
  total_anomalies: number;
  anomalies: MlAnomalyItem[];
  metrics: {
    observations_analyzed?: number;
    anomalies_detected?: number;
    anomaly_rate_pct?: number;
    unusual_drops?: number;
    unusual_spikes?: number;
  } | null;
  last_trained_at?: string;
  message?: string;
}

export interface MlForecastResponse {
  status: 'success' | 'insufficient_data' | 'not_found';
  model_name?: string;
  model_version?: string;
  validation_status?: string;
  product_id?: number;
  seller_id?: number;
  product_name?: string;
  currency?: string;
  observations?: number;
  min_required?: number;
  period_start?: string;
  period_end?: string;
  train_size?: number;
  test_size?: number;
  metrics?: {
    mae: number;
    rmse: number;
    mape_pct: number | null;
    baseline_naive_mae: number;
    baseline_naive_rmse: number;
    beats_baseline_mae: boolean;
  };
  forecasts?: {
    date: string;
    predicted_price: number;
    lower_bound: number;
    upper_bound: number;
  }[];
  limitation_note?: string | null;
  message?: string;
}

export interface MlRecommendationItem {
  status?: string;
  product_id: number;
  product_name?: string;
  current_price?: number;
  recommended_price?: number;
  positioning?: string;
  explanation?: string;
  confidence?: number;
  message?: string;
}

export interface MlRecommendationsListResponse {
  model_status: MlModelState;
  total: number;
  last_trained_at?: string;
  recommendations: MlRecommendationItem[];
  message?: string;
}

export interface MlTrainResponse {
  status: 'success' | 'partial' | 'insufficient_data';
  details: {
    sentiment: Record<string, unknown>;
    clustering: Record<string, unknown>;
    anomalies: Record<string, unknown>;
    recommendations: Record<string, unknown>;
  };
}

export interface MarketTrendsLiveResponse {
  primary_currency?: string | null;
  series: Record<string, string | number>[];
  category_variations: {
    category: string;
    avg_delta_pct: number;
    samples: number;
  }[];
  last_updated_at: string | null;
}
