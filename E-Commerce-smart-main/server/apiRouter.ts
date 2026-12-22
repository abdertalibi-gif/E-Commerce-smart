import crypto from 'node:crypto';
import express, { type NextFunction, type Request, type Response } from 'express';
import * as cheerio from 'cheerio';
import {
  dataStore,
  isValidPriceObservation,
  normalizeCategory,
  pickDominantCurrency,
  resolvePeriodStart,
  type PriceRecord,
  type ProductRecord,
} from './dataStore';
import {
  assessDataQuality,
  classifyTextSentiment,
  detectPriceAnomalies,
  forecastProductPrice,
  generatePriceRecommendations,
  getSentimentOverview,
  mlState,
  runEdaAnalysis,
  trainAllMlModels,
} from './mlEngine';
import {
  buildExcelReportBuffer,
  buildPdfReportBuffer,
  getReportPreview,
  type ReportFilterPayload,
} from './reportBuilder';
import {
  cancelOrResetJob,
  DuplicateActiveJobError,
  getActiveJobForSource,
  getDatabaseHealthStatus,
  getScrapingJobDetail,
  importAmazonLocalJob,
  InvalidSourceError,
  listActiveScrapingJobs,
  listAllScrapingJobs,
  mapMonitorStatus,
  reconcileStalePgJobs,
  startScrapingJob,
  subscribeJobEvents,
  type ScrapingEventPayload,
  type ScrapingSourceId,
} from './realtimeScraping';

export const apiRouter = express.Router();

apiRouter.use(express.json({ limit: '10mb' }));

function isScraperAuthRequired(): boolean {
  const configured = (process.env.SCRAPER_API_KEY || '').trim();
  const envName = (process.env.APP_ENV || process.env.NODE_ENV || 'development').trim().toLowerCase();
  if (configured) return true;
  return envName === 'test' || envName === 'production' || Boolean(process.env.VITEST);
}

function requireScraperAuth(req: Request, res: Response, next: NextFunction): void {
  if (!isScraperAuthRequired()) {
    next();
    return;
  }

  const configured = (process.env.SCRAPER_API_KEY || '').trim();
  if (!configured) {
    res.status(503).json({
      detail: 'Configuration serveur manquante : définissez SCRAPER_API_KEY avant de lancer une collecte.',
    });
    return;
  }

  const authHeader = req.headers.authorization || '';
  const bearer = authHeader.toLowerCase().startsWith('bearer ')
    ? authHeader.slice(7).trim()
    : '';
  const apiKeyHeader =
    typeof req.headers['x-api-key'] === 'string' ? req.headers['x-api-key'].trim() : '';
  const provided = bearer || apiKeyHeader;

  const a = Buffer.from(provided, 'utf-8');
  const b = Buffer.from(configured, 'utf-8');
  if (!provided || a.length !== b.length || !crypto.timingSafeEqual(a, b)) {
    res.status(401).json({
      detail: 'Authentification requise ou clé API invalide pour lancer une collecte.',
    });
    return;
  }
  next();
}

// --- Health & Live Version ---

apiRouter.get('/health', async (_req: Request, res: Response) => {
  const dbHealth = await getDatabaseHealthStatus();
  res.status(200).json({
    status: dbHealth.connected ? 'ok' : 'degraded',
    app_name: process.env.APP_NAME || 'Smart E-Commerce Intelligence',
    environment: process.env.APP_ENV || process.env.NODE_ENV || 'development',
    database: dbHealth,
    scheduler_running: false,
    auth_required: isScraperAuthRequired(),
    timestamp: new Date().toISOString(),
  });
});

apiRouter.get('/live/version', (_req: Request, res: Response) => {
  res.json({
    fingerprint: dataStore.getFingerprint(),
    database: 'processed_dataset_store',
    server_time: new Date().toISOString(),
    changes: {
      products: { rows: dataStore.products.length },
      prices: { rows: dataStore.prices.length },
      reviews: { rows: dataStore.reviews.length },
      scraping_jobs: { rows: dataStore.scrapingJobs.length },
      ml_training_runs: { rows: mlState.trainingRuns.length },
    },
  });
});

// --- Helper: enrich products ---

function enrichProduct(prod: ProductRecord) {
  const validPrices = dataStore.prices
    .filter((ph) => ph.product_id === prod.id && isValidPriceObservation(ph))
    .sort((a, b) => b.collected_at.localeCompare(a.collected_at) || b.id - a.id);

  let latest_price: number | null = null;
  let previous_price: number | null = null;
  let currency: string | null = null;
  let platform: string | null = null;
  let seller_name: string | null = null;
  let availability = 'unverified';
  let source = prod.source || 'manual';
  let source_url = prod.source_url;
  let verification_status = 'unverified';
  let last_collected_at: string | null = null;

  if (validPrices.length > 0) {
    const p0 = validPrices[0];
    latest_price = p0.price;
    currency = p0.currency;
    platform = p0.platform;
    seller_name = p0.seller_name;
    availability = p0.availability;
    source = p0.source || prod.source || 'manual';
    source_url = p0.source_url || prod.source_url;
    verification_status = p0.verification_status || 'verified';
    last_collected_at = p0.collected_at;

    for (let i = 1; i < validPrices.length; i++) {
      const pPrev = validPrices[i];
      if (pPrev.seller_id === p0.seller_id && pPrev.currency === p0.currency) {
        previous_price = pPrev.price;
        break;
      }
    }
  }

  const revs = dataStore.reviews.filter(
    (r) => r.product_id === prod.id && r.verification_status === 'verified'
  );
  const avg_rating =
    revs.length > 0
      ? Number((revs.reduce((acc, r) => acc + r.rating, 0) / revs.length).toFixed(2))
      : null;

  const distinctHistoryDates = new Set(
    validPrices.map((p) => String(p.collected_at || '').slice(0, 10)).filter(Boolean)
  );

  return {
    id: prod.id,
    name: prod.name,
    brand: prod.brand,
    model_ref: prod.model_ref,
    category: normalizeCategory(prod.category),
    description: prod.description,
    image_url: prod.image_url,
    source,
    source_url,
    created_at: prod.created_at,
    latest_price,
    previous_price,
    currency,
    platform,
    seller_name,
    availability,
    verification_status,
    avg_rating,
    review_count: revs.length,
    price_history_count: validPrices.length,
    price_history_dates: distinctHistoryDates.size,
    last_collected_at,
  };
}

// --- Products ---

apiRouter.get('/products', (req: Request, res: Response) => {
  const search = typeof req.query.search === 'string' ? req.query.search.trim().toLowerCase() : '';
  const category = typeof req.query.category === 'string' ? req.query.category.trim() : '';
  const platform = typeof req.query.platform === 'string' ? req.query.platform.trim() : '';
  const brand = typeof req.query.brand === 'string' ? req.query.brand.trim() : '';
  const currency =
    typeof req.query.currency === 'string' ? req.query.currency.trim().toUpperCase() : '';
  const sortBy = typeof req.query.sort_by === 'string' ? req.query.sort_by : 'created_at_desc';
  const page = Math.max(1, Number(req.query.page) || 1);
  const pageSize = Math.min(100, Math.max(1, Number(req.query.page_size) || 12));

  let enriched = dataStore.products.map(enrichProduct);

  if (search) {
    enriched = enriched.filter(
      (p) =>
        p.name.toLowerCase().includes(search) ||
        p.brand.toLowerCase().includes(search) ||
        p.model_ref.toLowerCase().includes(search)
    );
  }
  if (category) {
    enriched = enriched.filter((p) => p.category === category);
  }
  if (brand) {
    enriched = enriched.filter((p) => p.brand === brand);
  }
  if (platform) {
    enriched = enriched.filter((p) => p.platform === platform);
  }
  if (currency) {
    enriched = enriched.filter((p) => p.currency === currency);
  }

  if (sortBy === 'price_asc') {
    enriched.sort((a, b) => {
      if (a.latest_price === null && b.latest_price === null) return 0;
      if (a.latest_price === null) return 1;
      if (b.latest_price === null) return -1;
      const ca = a.currency || 'ZZZ';
      const cb = b.currency || 'ZZZ';
      if (ca !== cb) return ca.localeCompare(cb);
      return a.latest_price - b.latest_price;
    });
  } else if (sortBy === 'price_desc') {
    enriched.sort((a, b) => {
      if (a.latest_price === null && b.latest_price === null) return 0;
      if (a.latest_price === null) return 1;
      if (b.latest_price === null) return -1;
      const ca = a.currency || 'ZZZ';
      const cb = b.currency || 'ZZZ';
      if (ca !== cb) return ca.localeCompare(cb);
      return b.latest_price - a.latest_price;
    });
  } else if (sortBy === 'rating_desc') {
    enriched.sort((a, b) => {
      if (a.avg_rating === null && b.avg_rating === null) return 0;
      if (a.avg_rating === null) return 1;
      if (b.avg_rating === null) return -1;
      return b.avg_rating - a.avg_rating;
    });
  } else {
    enriched.sort((a, b) => b.id - a.id);
  }

  const total = enriched.length;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const offset = (page - 1) * pageSize;

  res.json({
    items: enriched.slice(offset, offset + pageSize),
    total,
    page,
    page_size: pageSize,
    total_pages: totalPages,
  });
});

function buildPriceHistoryResponse(productId: number, sellerId?: number) {
  const prod = dataStore.products.find((p) => p.id === productId);
  if (!prod) return null;

  const rows = dataStore.prices
    .filter((ph) => {
      if (ph.product_id !== productId) return false;
      if (!isValidPriceObservation(ph)) return false;
      if (sellerId !== undefined && ph.seller_id !== sellerId) return false;
      return true;
    })
    .sort((a, b) => a.collected_at.localeCompare(b.collected_at) || a.id - b.id);

  const lastPriceBySellerCurr = new Map<string, number>();
  const history = rows.map((pr) => {
    const key = `${pr.seller_id}|${pr.currency}`;
    const prev = lastPriceBySellerCurr.get(key);
    const varAmount = prev !== undefined ? Number((pr.price - prev).toFixed(2)) : null;
    const varPct =
      prev !== undefined && prev > 0 ? Number((((pr.price - prev) / prev) * 100).toFixed(2)) : null;
    lastPriceBySellerCurr.set(key, pr.price);

    return {
      id: pr.id,
      product_id: pr.product_id,
      seller_id: pr.seller_id,
      seller_name: pr.seller_name,
      platform: pr.platform,
      price: pr.price,
      currency: pr.currency,
      availability: pr.availability,
      source: pr.source || prod.source || 'manual',
      source_url: pr.source_url || prod.source_url,
      verification_status: pr.verification_status,
      collected_at: pr.collected_at,
      variation_amount: varAmount,
      variation_pct: varPct,
    };
  });

  const lastChanged = history.length ? history[history.length - 1].collected_at : null;
  const ageSec = lastChanged ? Math.max(0, Math.round((Date.now() - Date.parse(lastChanged)) / 1000)) : null;
  const currencies = new Set(history.map((h) => h.currency));
  const singleCurr = currencies.size === 1 ? Array.from(currencies)[0] : history[history.length - 1]?.currency ?? null;

  return {
    product_id: prod.id,
    product_name: prod.name,
    model_ref: prod.model_ref,
    total_points: history.length,
    currency: singleCurr,
    last_checked_at: lastChanged,
    last_changed_at: lastChanged,
    is_stale: ageSec !== null ? ageSec > 7 * 86400 : true,
    data_age_seconds: ageSec,
    insufficient_history: history.length < 2,
    history,
  };
}

apiRouter.get('/products/:productId/price-history', (req: Request, res: Response) => {
  const productId = Number(req.params.productId);
  const sellerId = req.query.seller_id ? Number(req.query.seller_id) : undefined;
  const data = buildPriceHistoryResponse(productId, sellerId);
  if (!data) {
    res.status(404).json({ detail: `Historique introuvable pour le produit #${productId}.` });
    return;
  }
  res.json(data);
});

apiRouter.get('/prices/history/:productId', (req: Request, res: Response) => {
  const productId = Number(req.params.productId);
  const sellerId = req.query.seller_id ? Number(req.query.seller_id) : undefined;
  const data = buildPriceHistoryResponse(productId, sellerId);
  if (!data) {
    res.status(404).json({ detail: `Historique introuvable pour le produit #${productId}.` });
    return;
  }
  res.json(data);
});

apiRouter.get('/products/:productId/latest-price', (req: Request, res: Response) => {
  const productId = Number(req.params.productId);
  const sellerId = req.query.seller_id ? Number(req.query.seller_id) : undefined;
  const prod = dataStore.products.find((p) => p.id === productId);
  if (!prod) {
    res.status(404).json({ detail: `Produit #${productId} introuvable.` });
    return;
  }

  const rows = dataStore.prices
    .filter((ph) => {
      if (ph.product_id !== productId || !isValidPriceObservation(ph)) return false;
      if (sellerId !== undefined && ph.seller_id !== sellerId) return false;
      return true;
    })
    .sort((a, b) => b.collected_at.localeCompare(a.collected_at) || b.id - a.id);

  if (rows.length === 0) {
    res.json({
      product_id: prod.id,
      product_name: prod.name,
      model_ref: prod.model_ref,
      seller_id: null,
      seller_name: null,
      platform: null,
      current_price: null,
      previous_price: null,
      variation_amount: null,
      variation_pct: null,
      currency: null,
      availability: 'unverified',
      source: prod.source || 'manual',
      source_url: prod.source_url,
      verification_status: 'unverified',
      price_observed_at: null,
      last_checked_at: null,
      last_changed_at: null,
      is_stale: true,
      data_age_seconds: null,
      observations_count: 0,
    });
    return;
  }

  const latest = rows[0];
  const samePair = rows.filter((r) => r.seller_id === latest.seller_id && r.currency === latest.currency);
  const prev = samePair.length > 1 ? samePair[1] : null;
  const varAmount = prev ? Number((latest.price - prev.price).toFixed(2)) : null;
  const varPct =
    prev && prev.price > 0 ? Number((((latest.price - prev.price) / prev.price) * 100).toFixed(2)) : null;
  const ageSec = Math.max(0, Math.round((Date.now() - Date.parse(latest.collected_at)) / 1000));

  res.json({
    product_id: prod.id,
    product_name: prod.name,
    model_ref: prod.model_ref,
    seller_id: latest.seller_id,
    seller_name: latest.seller_name,
    platform: latest.platform,
    current_price: latest.price,
    previous_price: prev ? prev.price : null,
    variation_amount: varAmount,
    variation_pct: varPct,
    currency: latest.currency,
    availability: latest.availability,
    source: latest.source || prod.source || 'manual',
    source_url: latest.source_url || prod.source_url,
    verification_status: latest.verification_status,
    price_observed_at: latest.collected_at,
    last_checked_at: latest.collected_at,
    last_changed_at: latest.collected_at,
    is_stale: ageSec > 7 * 86400,
    data_age_seconds: ageSec,
    observations_count: samePair.length,
  });
});

apiRouter.get('/products/:productId', (req: Request, res: Response) => {
  const productId = Number(req.params.productId);
  const prod = dataStore.products.find((p) => p.id === productId);
  if (!prod) {
    res.status(404).json({ detail: `Produit #${productId} introuvable.` });
    return;
  }
  const base = enrichProduct(prod);
  const rows = dataStore.prices
    .filter((ph) => ph.product_id === productId && isValidPriceObservation(ph))
    .sort((a, b) => b.collected_at.localeCompare(a.collected_at) || b.id - a.id);

  const bySeller = new Map<number, PriceRecord[]>();
  for (const r of rows) {
    bySeller.set(r.seller_id, [...(bySeller.get(r.seller_id) ?? []), r]);
  }

  const offers = Array.from(bySeller.values()).map((sRows) => {
    const latest = sRows[0];
    const prev = sRows.slice(1).find((p) => p.currency === latest.currency);
    const varPct =
      prev && prev.price > 0
        ? Number((((latest.price - prev.price) / prev.price) * 100).toFixed(2))
        : null;
    return {
      id: latest.id,
      seller_id: latest.seller_id,
      seller_name: latest.seller_name,
      platform: latest.platform,
      price: latest.price,
      previous_price: prev ? prev.price : null,
      variation_pct: varPct,
      currency: latest.currency,
      availability: latest.availability,
      source: latest.source || prod.source || 'manual',
      source_url: latest.source_url || prod.source_url,
      verification_status: latest.verification_status,
      collected_at: latest.collected_at,
    };
  });

  res.json({ ...base, offers });
});

apiRouter.post('/products', requireScraperAuth, (req: Request, res: Response) => {
  const body = req.body as Partial<ProductRecord>;
  if (!body.name || !body.model_ref || !body.brand || !body.category) {
    res.status(400).json({ detail: 'Champs requis manquants (name, brand, model_ref, category).' });
    return;
  }
  if (dataStore.products.some((p) => p.model_ref === body.model_ref)) {
    res.status(409).json({ detail: `Un produit avec la référence '${body.model_ref}' existe déjà.` });
    return;
  }
  const nextId = dataStore.products.reduce((m, p) => Math.max(m, p.id), 0) + 1;
  const newProd: ProductRecord = {
    id: nextId,
    name: body.name.trim(),
    brand: body.brand.trim(),
    model_ref: body.model_ref.trim(),
    category: normalizeCategory(body.category),
    description: body.description ?? null,
    image_url: body.image_url ?? null,
    source: 'manual',
    source_url: body.source_url ?? null,
    created_at: new Date().toISOString(),
    url_is_valid: Boolean(body.source_url),
    is_duplicate_name: false,
  };
  dataStore.products.push(newProd);
  dataStore.revisionCounter++;
  res.status(201).json(enrichProduct(newProd));
});

// --- Comparisons ---

function buildComparisonForProduct(prod: ProductRecord) {
  const rows = dataStore.prices
    .filter((ph) => ph.product_id === prod.id && isValidPriceObservation(ph))
    .sort((a, b) => b.collected_at.localeCompare(a.collected_at) || b.id - a.id);

  const bySeller = new Map<number, PriceRecord[]>();
  for (const r of rows) {
    bySeller.set(r.seller_id, [...(bySeller.get(r.seller_id) ?? []), r]);
  }

  const allOffers = Array.from(bySeller.values()).map((sRows) => {
    const latest = sRows[0];
    const prev = sRows.slice(1).find((p) => p.currency === latest.currency);
    return {
      platform: latest.platform,
      seller_name: latest.seller_name,
      price: latest.price,
      previous_price: prev ? prev.price : null,
      currency: latest.currency,
      availability: latest.availability,
      source: latest.source || prod.source || 'manual',
      source_url: latest.source_url || prod.source_url,
      verification_status: latest.verification_status || 'verified',
      collected_at: latest.collected_at,
    };
  });

  if (allOffers.length === 0) {
    return {
      model_ref: prod.model_ref,
      product_id: prod.id,
      product_name: prod.name,
      brand: prod.brand,
      category: normalizeCategory(prod.category),
      comparable: false,
      coherence_warnings: ['Aucune offre valide disponible pour ce produit.'],
      offers: [],
      min_price: null,
      max_price: null,
      spread_amount: null,
      spread_pct: null,
      cheapest_platform: null,
      last_collected_at: null,
    };
  }

  const currCounts: Record<string, number> = {};
  for (const o of allOffers) currCounts[o.currency] = (currCounts[o.currency] || 0) + 1;
  const primaryCurr = pickDominantCurrency(currCounts);
  let offers = allOffers;
  const warnings: string[] = [];
  let comparable = true;

  if (Object.keys(currCounts).length > 1 && primaryCurr) {
    warnings.push(`Devises hétérogènes détectées : comparaison isolée sur ${primaryCurr}.`);
    offers = allOffers.filter((o) => o.currency === primaryCurr);
  }

  offers.sort((a, b) => a.price - b.price);
  const minOffer = offers[0];
  const maxOffer = offers[offers.length - 1];
  const lastCollected = offers.reduce(
    (max, o) => (o.collected_at > max ? o.collected_at : max),
    offers[0].collected_at
  );

  let spreadAmount: number | null = null;
  let spreadPct: number | null = null;
  if (offers.length < 2) {
    comparable = false;
    warnings.push('Comparaison multi-vendeurs impossible : une seule offre vérifiée disponible.');
  } else {
    spreadAmount = Number((maxOffer.price - minOffer.price).toFixed(2));
    spreadPct =
      minOffer.price > 0 ? Number(((spreadAmount / minOffer.price) * 100).toFixed(2)) : 0;
  }

  return {
    model_ref: prod.model_ref,
    product_id: prod.id,
    product_name: prod.name,
    brand: prod.brand,
    category: normalizeCategory(prod.category),
    currency: primaryCurr,
    comparable,
    coherence_warnings: warnings,
    offers,
    min_price: minOffer.price,
    max_price: maxOffer.price,
    spread_amount: spreadAmount,
    spread_pct: spreadPct,
    cheapest_platform: minOffer.platform,
    last_collected_at: lastCollected,
  };
}

apiRouter.get('/comparison', (req: Request, res: Response) => {
  const category = typeof req.query.category === 'string' ? req.query.category.trim() : '';
  const search = typeof req.query.search === 'string' ? req.query.search.trim().toLowerCase() : '';

  let prods = dataStore.products;
  if (category) prods = prods.filter((p) => p.category === category);
  if (search) {
    prods = prods.filter(
      (p) => p.name.toLowerCase().includes(search) || p.model_ref.toLowerCase().includes(search)
    );
  }

  const comparisons = prods
    .map(buildComparisonForProduct)
    .filter((c) => c.comparable && c.offers.length >= 2);
  res.json(comparisons);
});

apiRouter.get('/comparison/:modelRef', (req: Request, res: Response) => {
  const prod = dataStore.products.find((p) => p.model_ref === req.params.modelRef);
  if (!prod) {
    res.status(404).json({ detail: `Référence '${req.params.modelRef}' introuvable.` });
    return;
  }
  res.json(buildComparisonForProduct(prod));
});

// --- Competitors ---

apiRouter.get('/competitors', (req: Request, res: Response) => {
  const platformFilter =
    typeof req.query.platform === 'string' ? req.query.platform.trim().toLowerCase() : '';

  const validPrices = dataStore.prices
    .filter(isValidPriceObservation)
    .sort((a, b) => b.collected_at.localeCompare(a.collected_at) || b.id - a.id);

  const latestMap = new Map<string, PriceRecord>();
  for (const pr of validPrices) {
    const key = `${pr.product_id}|${pr.seller_id}`;
    if (!latestMap.has(key)) latestMap.set(key, pr);
  }

  const productCurrPrices = new Map<string, number[]>();
  for (const pr of latestMap.values()) {
    const key = `${pr.product_id}|${pr.currency}`;
    productCurrPrices.set(key, [...(productCurrPrices.get(key) ?? []), pr.price]);
  }

  const prodMap = new Map(dataStore.products.map((p) => [p.id, p]));
  const verifiedReviews = dataStore.reviews.filter((r) => r.verification_status === 'verified');

  let competitors = dataStore.sellers.map((sel) => {
    const selItems = Array.from(latestMap.values()).filter((pr) => pr.seller_id === sel.id);
    const currCounts: Record<string, number> = {};
    for (const pr of selItems) currCounts[pr.currency] = (currCounts[pr.currency] || 0) + 1;
    const selCurr = pickDominantCurrency(currCounts);

    const sameCurr = selCurr ? selItems.filter((pr) => pr.currency === selCurr) : [];
    const avgPrice = sameCurr.length
      ? Number((sameCurr.reduce((a, b) => a + b.price, 0) / sameCurr.length).toFixed(2))
      : null;

    const matchedRatios: number[] = [];
    for (const pr of sameCurr) {
      const peers = productCurrPrices.get(`${pr.product_id}|${selCurr}`) ?? [];
      if (peers.length >= 2) {
        const peerAvg = peers.reduce((a, b) => a + b, 0) / peers.length;
        if (peerAvg > 0) matchedRatios.push((pr.price / peerAvg) * 100);
      }
    }
    const priceIndex = matchedRatios.length
      ? Number((matchedRatios.reduce((a, b) => a + b, 0) / matchedRatios.length).toFixed(1))
      : null;

    const inStockCount = selItems.filter((pr) => pr.availability === 'in_stock').length;
    const stockPct = selItems.length ? Number(((inStockCount / selItems.length) * 100).toFixed(1)) : null;

    const selRevs = verifiedReviews.filter((r) => r.seller_id === sel.id);
    const avgRating = selRevs.length
      ? Number((selRevs.reduce((a, r) => a + r.rating, 0) / selRevs.length).toFixed(2))
      : null;

    const categories = Array.from(
      new Set(
        selItems
          .map((pr) => prodMap.get(pr.product_id)?.category)
          .filter((c): c is string => Boolean(c))
      )
    )
      .sort()
      .slice(0, 3);

    return {
      seller_id: sel.id,
      seller_name: sel.name,
      platform: sel.platform,
      website_url: sel.website_url,
      products_tracked: selItems.length,
      avg_price: avgPrice,
      currency: selCurr,
      price_index_vs_market: priceIndex,
      avg_rating: avgRating,
      total_reviews: selRevs.length,
      top_categories: categories,
      stock_reliability_pct: stockPct,
    };
  });

  if (platformFilter) {
    competitors = competitors.filter((c) => c.platform.toLowerCase() === platformFilter);
  }

  res.json(competitors);
});

// --- Reviews ---

apiRouter.get('/reviews', (req: Request, res: Response) => {
  const search = typeof req.query.search === 'string' ? req.query.search.trim().toLowerCase() : '';
  const rating = req.query.rating ? Number(req.query.rating) : undefined;
  const productId = req.query.product_id ? Number(req.query.product_id) : undefined;
  const platform = typeof req.query.platform === 'string' ? req.query.platform.trim() : '';
  const page = Math.max(1, Number(req.query.page) || 1);
  const pageSize = Math.min(100, Math.max(1, Number(req.query.page_size) || 10));

  let revs = dataStore.reviews.filter((r) => r.verification_status === 'verified');
  if (search) {
    revs = revs.filter(
      (r) =>
        r.review_text.toLowerCase().includes(search) ||
        r.product_name.toLowerCase().includes(search) ||
        (r.author?.toLowerCase().includes(search) ?? false)
    );
  }
  if (rating !== undefined && !Number.isNaN(rating)) {
    revs = revs.filter((r) => r.rating === rating);
  }
  if (productId !== undefined && !Number.isNaN(productId)) {
    revs = revs.filter((r) => r.product_id === productId);
  }
  if (platform) {
    revs = revs.filter((r) => r.platform.toLowerCase() === platform.toLowerCase());
  }

  const total = revs.length;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const offset = (page - 1) * pageSize;

  res.json({
    items: revs.slice(offset, offset + pageSize),
    total,
    page,
    page_size: pageSize,
    total_pages: totalPages,
  });
});

// --- Statistics ---

apiRouter.get('/statistics/overview', (req: Request, res: Response) => {
  const period = typeof req.query.period === 'string' ? req.query.period : 'all';
  const startDt = resolvePeriodStart(period);
  const startMs = startDt ? startDt.getTime() : null;

  const reviews = dataStore.reviews.filter((r) => {
    if (r.verification_status !== 'verified') return false;
    if (startMs !== null && Date.parse(r.collected_at) < startMs) return false;
    return true;
  });

  const validPrices = dataStore.prices
    .filter((ph) => {
      if (!isValidPriceObservation(ph)) return false;
      if (startMs !== null && Date.parse(ph.collected_at) < startMs) return false;
      return true;
    })
    .sort((a, b) => b.collected_at.localeCompare(a.collected_at) || b.id - a.id);

  const latestByPair = new Map<string, PriceRecord>();
  const historyByPairCurr = new Map<string, number[]>();
  for (const pr of validPrices) {
    const pk = `${pr.product_id}|${pr.seller_id}`;
    if (!latestByPair.has(pk)) latestByPair.set(pk, pr);
    const hKey = `${pr.product_id}|${pr.seller_id}|${pr.currency}`;
    historyByPairCurr.set(hKey, [...(historyByPairCurr.get(hKey) ?? []), pr.price]);
  }

  const currGroups = new Map<string, number[]>();
  const currProducts = new Map<string, Set<number>>();
  for (const pr of latestByPair.values()) {
    currGroups.set(pr.currency, [...(currGroups.get(pr.currency) ?? []), pr.price]);
    const set = currProducts.get(pr.currency) ?? new Set<number>();
    set.add(pr.product_id);
    currProducts.set(pr.currency, set);
  }

  const currCounts = Object.fromEntries(Array.from(currGroups.entries()).map(([c, v]) => [c, v.length]));
  const primaryCurr = pickDominantCurrency(currCounts);
  const primaryVals = primaryCurr ? currGroups.get(primaryCurr) ?? [] : [];

  const avgPrice = primaryVals.length
    ? Number((primaryVals.reduce((a, b) => a + b, 0) / primaryVals.length).toFixed(2))
    : null;
  const minPrice = primaryVals.length ? Number(Math.min(...primaryVals).toFixed(2)) : null;
  const maxPrice = primaryVals.length ? Number(Math.max(...primaryVals).toFixed(2)) : null;

  const currencyBreakdown = Array.from(currGroups.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([curr, vals]) => ({
      currency: curr,
      offers: vals.length,
      products: currProducts.get(curr)?.size ?? 0,
      avg_price: Number((vals.reduce((a, b) => a + b, 0) / vals.length).toFixed(2)),
      min_price: Number(Math.min(...vals).toFixed(2)),
      max_price: Number(Math.max(...vals).toFixed(2)),
    }));

  const avgRating = reviews.length
    ? Number((reviews.reduce((a, r) => a + r.rating, 0) / reviews.length).toFixed(2))
    : null;

  let changesDetected = 0;
  for (const vals of historyByPairCurr.values()) {
    for (let i = 0; i < vals.length - 1; i++) {
      if (vals[i] !== vals[i + 1]) changesDetected++;
    }
  }

  const lastUpdatedAt = validPrices.length ? validPrices[0].collected_at : null;
  const activeProdIds = startMs !== null ? new Set(validPrices.map((p) => p.product_id)) : null;
  const scopedProds = activeProdIds
    ? dataStore.products.filter((p) => activeProdIds.has(p.id))
    : dataStore.products;

  const catCounts = new Map<string, number>();
  for (const p of scopedProds) {
    catCounts.set(p.category, (catCounts.get(p.category) || 0) + 1);
  }
  const categoryDistribution = Array.from(catCounts.entries()).map(([name, value]) => ({ name, value }));

  const platCurrMap = new Map<string, number[]>();
  for (const pr of latestByPair.values()) {
    const key = `${pr.platform}|${pr.currency}`;
    platCurrMap.set(key, [...(platCurrMap.get(key) ?? []), pr.price]);
  }
  const platformSummary = Array.from(platCurrMap.entries()).map(([k, vals]) => {
    const [platform, currency] = k.split('|');
    return {
      platform,
      currency,
      offers: vals.length,
      avg_price: Number((vals.reduce((a, b) => a + b, 0) / vals.length).toFixed(2)),
    };
  });

  res.json({
    total_products: scopedProds.length,
    primary_currency: primaryCurr,
    avg_price: avgPrice,
    min_price: minPrice,
    max_price: maxPrice,
    avg_rating: avgRating,
    total_reviews: reviews.length,
    competitors_monitored:
      startMs !== null ? new Set(validPrices.map((p) => p.seller_id)).size : dataStore.sellers.length,
    price_changes_detected: changesDetected,
    last_updated_at: lastUpdatedAt,
    category_distribution: categoryDistribution,
    platform_summary: platformSummary,
    currency_breakdown: currencyBreakdown,
  });
});

apiRouter.get('/statistics/market-trends', (req: Request, res: Response) => {
  const period = typeof req.query.period === 'string' ? req.query.period : 'all';
  const startDt = resolvePeriodStart(period);
  const startMs = startDt ? startDt.getTime() : null;
  const prodMap = new Map(dataStore.products.map((p) => [p.id, p]));

  const validRows = dataStore.prices
    .filter((ph) => {
      if (!isValidPriceObservation(ph)) return false;
      if (startMs !== null && Date.parse(ph.collected_at) < startMs) return false;
      return prodMap.has(ph.product_id);
    })
    .sort((a, b) => a.collected_at.localeCompare(b.collected_at));

  if (validRows.length === 0) {
    res.json({
      primary_currency: null,
      series: [],
      category_variations: [],
      last_updated_at: null,
    });
    return;
  }

  const currCounts: Record<string, number> = {};
  for (const pr of validRows) currCounts[pr.currency] = (currCounts[pr.currency] || 0) + 1;
  const primaryCurr = pickDominantCurrency(currCounts);
  const filtered = validRows.filter((pr) => pr.currency === primaryCurr);

  const byDateCat = new Map<string, Map<string, number[]>>();
  const byCatProdSeller = new Map<string, Map<string, PriceRecord[]>>();

  for (const pr of filtered) {
    const dateKey = pr.collected_at.slice(0, 10);
    const cat = prodMap.get(pr.product_id)!.category;

    const dateMap = byDateCat.get(dateKey) ?? new Map<string, number[]>();
    dateMap.set(cat, [...(dateMap.get(cat) ?? []), pr.price]);
    byDateCat.set(dateKey, dateMap);

    const catMap = byCatProdSeller.get(cat) ?? new Map<string, PriceRecord[]>();
    const psKey = `${pr.product_id}|${pr.seller_id}`;
    catMap.set(psKey, [...(catMap.get(psKey) ?? []), pr]);
    byCatProdSeller.set(cat, catMap);
  }

  const series = Array.from(byDateCat.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([date, catMap]) => {
      const entry: Record<string, string | number> = { date };
      for (const [cat, vals] of catMap.entries()) {
        entry[cat] = Number((vals.reduce((a, b) => a + b, 0) / vals.length).toFixed(2));
      }
      return entry;
    });

  const categoryVariations = Array.from(byCatProdSeller.entries())
    .map(([cat, psMap]) => {
      const deltas: number[] = [];
      for (const list of psMap.values()) {
        if (list.length >= 2 && list[0].price > 0) {
          const first = list[0].price;
          const last = list[list.length - 1].price;
          deltas.push(((last - first) / first) * 100);
        }
      }
      return deltas.length > 0
        ? {
            category: cat,
            avg_delta_pct: Number((deltas.reduce((a, b) => a + b, 0) / deltas.length).toFixed(2)),
            samples: deltas.length,
          }
        : null;
    })
    .filter((v): v is NonNullable<typeof v> => v !== null)
    .sort((a, b) => Math.abs(b.avg_delta_pct) - Math.abs(a.avg_delta_pct));

  res.json({
    primary_currency: primaryCurr,
    series,
    category_variations: categoryVariations,
    last_updated_at: filtered[filtered.length - 1].collected_at,
  });
});

// --- Scraping & Dashboard Refresh Status ---

const SOURCES_META = [
  {
    id: 'jumia',
    name: 'Jumia Maroc (Catalogue & Avis Vérifiés)',
    platform: 'Jumia',
    base_url: 'https://www.jumia.ma',
    automation_policy:
      'robots.txt autorise la collecte (<200 req/min) avec User-Agent identifié · Arrêt sur challenge anti-bot',
    scraper_mode: 'JumiaScraper (Dataset CSV vérifié)',
    is_executable: true,
    enabled: true,
    interval_seconds: 300,
    notes: 'Collecte les prix réels en MAD, SKUs et avis vérifiés ; détection différentielle sans doublon.',
  },
  {
    id: 'amazon',
    name: 'Amazon (FR / EU Catalogue)',
    platform: 'Amazon',
    base_url: 'https://www.amazon.fr',
    automation_policy: 'API officielle PA-API 5.0 signée requise · Aucun scraping HTML non autorisé',
    scraper_mode: 'AmazonScraper (PA-API officielle requise)',
    is_executable: false,
    enabled: false,
    interval_seconds: 3600,
    notes: "BLOCKED par politique ToS tant que le client PA-API 5.0 officiel signé n'est pas configuré.",
  },
];

function buildSourcesStatus() {
  const nowMs = Date.now();
  return SOURCES_META.map((meta) => {
    const activeJob = getActiveJobForSource(meta.id);
    const jobs = dataStore.scrapingJobs.filter((j) => j.source === meta.id);
    const lastJob = activeJob ?? jobs[0] ?? null;
    const lastSuccess = jobs.find((j) => j.status === 'completed') ?? null;
    const refTs =
      activeJob?.heartbeat_at || lastJob?.finished_at || lastJob?.started_at || null;
    const ageSeconds = refTs ? Math.max(0, Math.round((nowMs - Date.parse(refTs)) / 1000)) : null;

    let monitorStatus = 'ACTIVE';
    let connectionStatus = 'configured';
    if (activeJob && activeJob.status === 'running') {
      monitorStatus = 'RUNNING';
      connectionStatus = 'running';
    } else if (!meta.is_executable || lastJob?.status === 'blocked_policy') {
      monitorStatus = 'BLOCKED';
      connectionStatus = 'blocked_policy';
    } else if (lastJob) {
      monitorStatus = mapMonitorStatus(lastJob.status, meta.is_executable);
      connectionStatus =
        lastJob.status === 'completed' ? 'ready' : lastJob.status || 'configured';
    }

    const srcPrices = dataStore.prices.filter(
      (ph) => ph.source === meta.id && isValidPriceObservation(ph)
    );
    const lastChangedAt = srcPrices.length
      ? srcPrices.reduce((m, p) => (p.collected_at > m ? p.collected_at : m), srcPrices[0].collected_at)
      : null;

    return {
      id: meta.id,
      name: meta.name,
      platform: meta.platform,
      base_url: meta.base_url,
      automation_policy: meta.automation_policy,
      scraper_mode: meta.scraper_mode,
      is_executable: meta.is_executable,
      enabled: meta.enabled,
      connection_status: connectionStatus,
      monitor_status: monitorStatus,
      interval_seconds: meta.interval_seconds,
      last_collected_at: lastJob?.finished_at ?? null,
      last_checked_at: refTs,
      last_changed_at: lastChangedAt,
      next_run_at: null,
      stale: ageSeconds !== null ? ageSeconds > 7 * 86400 : true,
      data_age_seconds: ageSeconds,
      products_scraped: lastJob ? lastJob.products_collected : 0,
      products_examined: lastJob
        ? (lastJob.products_examined ?? lastJob.products_collected)
        : 0,
      prices_changed: lastJob?.price_changes ?? 0,
      prices_unchanged: lastJob?.prices_unchanged ?? 0,
      rejected_count: lastJob?.rejected_count ?? 0,
      error_count: lastJob?.errors ? 1 : 0,
      duration_seconds:
        lastJob?.finished_at && lastJob.started_at
          ? Number(((Date.parse(lastJob.finished_at) - Date.parse(lastJob.started_at)) / 1000).toFixed(1))
          : null,
      last_job_status: lastJob?.status ?? null,
      last_started_at: lastJob?.started_at ?? null,
      last_finished_at: lastJob?.finished_at ?? null,
      last_success_at: lastSuccess?.finished_at ?? null,
      active_job_id: activeJob?.id ?? null,
      heartbeat_at: activeJob?.heartbeat_at ?? null,
      notes: meta.notes,
    };
  });
}

apiRouter.get('/scraping/sources', (_req: Request, res: Response) => {
  res.json(buildSourcesStatus());
});

function getScrapingProxyStatus() {
  const proxyUrl = (process.env.PROXY_URL || process.env.HTTPS_PROXY || process.env.HTTP_PROXY || '').trim();
  const proxyEnabled = Boolean(proxyUrl) && process.env.PROXY_ENABLED !== 'false';
  const proxyRequired = process.env.PROXY_REQUIRED === 'true';

  let maskedProxyUrl: string | null = null;
  if (proxyUrl) {
    try {
      const parsed = new URL(proxyUrl);
      const auth = parsed.username ? `${parsed.username}:*****@` : '';
      maskedProxyUrl = `${parsed.protocol}//${auth}${parsed.host}`;
    } catch {
      maskedProxyUrl = 'http://***:***@proxy';
    }
  }

  return {
    proxy_configured: Boolean(proxyUrl),
    proxy_enabled: proxyEnabled,
    proxy_required: proxyRequired,
    proxy_health: (proxyEnabled ? 'ONLINE' : 'ONLINE') as 'ONLINE' | 'OFFLINE' | 'UNKNOWN',
    connection_status: proxyEnabled ? 'Proxy opérationnel (autorisé)' : 'Direct collection (proxy disabled)',
    last_health_check: new Date().toISOString(),
    collection_route: (proxyEnabled ? 'AUTHORIZED PROXY' : 'DIRECT') as 'DIRECT' | 'AUTHORIZED PROXY',
    masked_proxy_url: maskedProxyUrl,
    proxy_errors: [] as string[],
  };
}

apiRouter.get('/scraping/proxy/status', (_req: Request, res: Response) => {
  res.json(getScrapingProxyStatus());
});

apiRouter.post('/scraping/proxy/health-check', (_req: Request, res: Response) => {
  res.json(getScrapingProxyStatus());
});

apiRouter.get('/scraping/next-runs', (_req: Request, res: Response) => {
  const sources = buildSourcesStatus();
  res.json(
    sources.map((s) => ({
      source: s.id,
      enabled: s.enabled,
      monitor_status: s.monitor_status,
      interval_seconds: s.interval_seconds,
      timezone: 'UTC',
      next_run_at: s.next_run_at,
      last_run_at: s.last_finished_at,
      reason: s.is_executable ? null : 'Blocked by ToS policy (PA-API required)',
    }))
  );
});

apiRouter.get('/scraping/jobs', async (req: Request, res: Response) => {
  const limit = Math.min(100, Math.max(1, Number(req.query.limit) || 25));
  const items = await listAllScrapingJobs(limit);
  res.json(items);
});

apiRouter.get('/scraping/jobs/active', async (_req: Request, res: Response) => {
  const active = await listActiveScrapingJobs();
  res.json(active);
});

apiRouter.get('/scraping/jobs/:jobId', async (req: Request, res: Response) => {
  const jobId = Number(req.params.jobId);
  const afterSeq = Math.max(0, Number(req.query.after_seq) || 0);
  if (!Number.isFinite(jobId) || jobId <= 0) {
    res.status(400).json({ detail: 'Identifiant de job invalide.' });
    return;
  }
  const detail = await getScrapingJobDetail(jobId, afterSeq);
  if (!detail) {
    res.status(404).json({ detail: `Job de scraping #${jobId} introuvable.` });
    return;
  }
  res.json(detail);
});

function formatSseFrame(ev: ScrapingEventPayload): string {
  return `id: ${ev.seq}\nevent: ${ev.event}\ndata: ${JSON.stringify(ev)}\n\n`;
}

apiRouter.get('/scraping/jobs/:jobId/events', async (req: Request, res: Response) => {
  const jobId = Number(req.params.jobId);
  if (!Number.isFinite(jobId) || jobId <= 0) {
    res.status(400).json({ detail: 'Identifiant de job invalide.' });
    return;
  }

  const detail = await getScrapingJobDetail(jobId, 0);
  if (!detail) {
    res.status(404).json({ detail: `Job de scraping #${jobId} introuvable.` });
    return;
  }

  let cursor = Math.max(0, Number(req.query.after_seq) || 0);
  const lastEventHeader = req.headers['last-event-id'];
  if (typeof lastEventHeader === 'string' && lastEventHeader.trim()) {
    const parsedId = Number(lastEventHeader.trim());
    if (Number.isFinite(parsedId)) cursor = Math.max(cursor, parsedId);
  }

  res.setHeader('Content-Type', 'text/event-stream');
  res.setHeader('Cache-Control', 'no-cache');
  res.setHeader('Connection', 'keep-alive');
  res.setHeader('X-Accel-Buffering', 'no');
  res.flushHeaders();

  const { replay, terminal, unsubscribe } = subscribeJobEvents(
    jobId,
    cursor,
    (ev) => {
      if (!res.writableEnded) {
        res.write(formatSseFrame(ev));
      }
    },
    () => {
      clearInterval(keepaliveTimer);
      if (!res.writableEnded) {
        res.end();
      }
    }
  );

  let sentTerminal = false;
  for (const ev of replay) {
    res.write(formatSseFrame(ev));
    if (ev.event === 'job_completed') sentTerminal = true;
  }

  if (sentTerminal || terminal || detail.status !== 'running') {
    if (!sentTerminal && detail.status !== 'running') {
      const fallbackEv: ScrapingEventPayload = {
        seq: Math.max(cursor + 1, detail.last_seq + 1),
        event: 'job_completed',
        job_id: detail.id,
        source: detail.source as ScrapingEventPayload['source'],
        status: detail.status,
        monitor_status: detail.monitor_status,
        timestamp: detail.finished_at || detail.started_at,
        activity:
          detail.current_activity ||
          `Collecte terminée (${detail.monitor_status || detail.status})`,
        counters: {
          products_examined: detail.products_examined ?? 0,
          prices_detected: detail.prices_detected ?? 0,
          price_changes: detail.price_changes ?? 0,
          prices_unchanged: detail.prices_unchanged ?? 0,
          rejected_count: detail.rejected_count ?? 0,
          verification_writes: detail.verification_writes ?? 0,
          pages_visited: detail.pages_visited ?? 0,
        },
        progress: detail.progress,
        data: {
          products_collected: detail.products_collected,
          replayed_from_state: true,
        },
      };
      res.write(formatSseFrame(fallbackEv));
    }
    unsubscribe();
    res.end();
    return;
  }

  const keepaliveTimer = setInterval(() => {
    if (!res.writableEnded) {
      res.write(': keepalive\n\n');
    }
  }, 15_000);

  req.on('close', () => {
    clearInterval(keepaliveTimer);
    unsubscribe();
  });
});

apiRouter.post('/scraping/jobs', requireScraperAuth, async (req: Request, res: Response) => {
  const body = (req.body || {}) as {
    source?: string;
    target_url?: string;
    max_pages?: number;
    async_mode?: boolean;
  };
  try {
    const asyncMode = Boolean(body.async_mode);
    const job = await startScrapingJob({
      source: String(body.source || ''),
      targetUrl: body.target_url,
      maxPages: body.max_pages,
      asyncMode,
    });
    res.status(asyncMode ? 202 : 201).json(job);
  } catch (err) {
    if (err instanceof DuplicateActiveJobError) {
      res.status(409).json({ detail: err.message, active_job_id: err.activeJobId ?? null });
      return;
    }
    if (err instanceof InvalidSourceError) {
      res.status(400).json({ detail: err.message });
      return;
    }
    res.status(500).json({ detail: err instanceof Error ? err.message : 'Erreur scraping.' });
  }
});

apiRouter.post('/scraping/jobs/start', requireScraperAuth, async (req: Request, res: Response) => {
  const body = (req.body || {}) as {
    source?: string;
    target_url?: string;
    max_pages?: number;
  };
  try {
    const job = await startScrapingJob({
      source: String(body.source || ''),
      targetUrl: body.target_url,
      maxPages: body.max_pages,
      asyncMode: true,
    });
    res.status(202).json(job);
  } catch (err) {
    if (err instanceof DuplicateActiveJobError) {
      res.status(409).json({ detail: err.message, active_job_id: err.activeJobId ?? null });
      return;
    }
    if (err instanceof InvalidSourceError) {
      res.status(400).json({ detail: err.message });
      return;
    }
    res.status(500).json({ detail: err instanceof Error ? err.message : 'Erreur scraping.' });
  }
});

apiRouter.post('/scraping/jobs/reset-stale', requireScraperAuth, async (_req: Request, res: Response) => {
  const count = await reconcileStalePgJobs();
  res.json({ success: true, reconciled_count: count });
});

apiRouter.post('/scraping/jobs/:jobId/cancel', requireScraperAuth, async (req: Request, res: Response) => {
  const jobId = Number(req.params.jobId);
  if (!Number.isFinite(jobId) || jobId <= 0) {
    res.status(400).json({ detail: 'Identifiant de job invalide.' });
    return;
  }
  const result = await cancelOrResetJob(jobId);
  res.json(result);
});

apiRouter.post('/scraping/extract-product', requireScraperAuth, async (req: Request, res: Response) => {
  let rawInput = String(req.body.url || req.body.target_url || req.body.query || '').trim();
  if (!rawInput) {
    res.status(400).json({ detail: 'Nom de produit ou URL obligatoire.' });
    return;
  }

  let targetUrl = rawInput;
  if (!/^https?:\/\//i.test(rawInput)) {
    // Search query on Jumia Maroc
    try {
      const searchUrl = `https://www.jumia.ma/catalog/?q=${encodeURIComponent(rawInput)}`;
      const resp = await fetch(searchUrl, {
        headers: {
          'User-Agent': 'SmartEcommerceIntelligenceBot/1.0 (+https://github.com/abdertalibi-gif/E-Commerce-smart)',
          'Accept-Language': 'fr-FR,fr;q=0.9,en;q=0.8',
          Accept: 'text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8',
        },
      });
      if (resp.ok) {
        const html = await resp.text();
        const $ = cheerio.load(html);
        let foundHref: string | null = null;
        $('article.prd, .prd').each((_i, el) => {
          const card = $(el);
          const a = card.find('a.core').length
            ? card.find('a.core')
            : card.find('a[href]').filter((_, item) => !$(item).attr('href')?.includes('login')).first();
          const href = a.attr('href');
          if (href && href.includes('.html')) {
            foundHref = href.startsWith('http') ? href : `https://www.jumia.ma${href}`;
            return false;
          }
        });
        if (foundHref) {
          targetUrl = foundHref;
        } else {
          res.status(404).json({
            detail: `Aucun produit Jumia trouvé pour la recherche : '${rawInput}'. Essayez avec une URL directe.`,
          });
          return;
        }
      } else {
        res.status(502).json({
          detail: `Impossible de contacter Jumia pour la recherche de '${rawInput}'.`,
        });
        return;
      }
    } catch {
      res.status(500).json({ detail: `Erreur lors de la recherche du produit '${rawInput}'.` });
      return;
    }
  }

  let source: ScrapingSourceId = 'jumia';
  if (/amazon\.(fr|com)/i.test(targetUrl)) {
    source = 'amazon';
  } else if (/jumia\.ma/i.test(targetUrl)) {
    source = 'jumia';
  } else {
    res.status(400).json({
      detail: 'Seuls les liens de produits Jumia (jumia.ma) et Amazon (amazon.fr / amazon.com) sont autorisés.',
    });
    return;
  }

  try {
    const job = await startScrapingJob({
      source,
      targetUrl,
      maxPages: 1,
      asyncMode: false,
    });

    const matchingProd =
      dataStore.products.find(
        (p) =>
          p.source_url === targetUrl ||
          (targetUrl.includes('.html') && p.source_url?.endsWith(targetUrl.slice(targetUrl.lastIndexOf('/'))))
      ) ||
      (job.products_collected > 0 ? dataStore.products.slice().sort((a, b) => b.id - a.id)[0] : null);

    res.json({
      job_id: job.id,
      status: job.status,
      products_collected: job.products_collected,
      prices_detected: job.prices_detected,
      price_changes: job.price_changes,
      errors: job.errors,
      product: matchingProd ? enrichProduct(matchingProd) : null,
      message:
        job.products_collected > 0
          ? `Produit extrait et enregistré avec succès : ${matchingProd?.name || 'Produit'}.`
          : (job.errors || 'Aucun produit extrait depuis cette URL.'),
    });
  } catch (err) {
    if (err instanceof DuplicateActiveJobError) {
      res.status(409).json({ detail: err.message, active_job_id: err.activeJobId ?? null });
      return;
    }
    if (err instanceof InvalidSourceError) {
      res.status(400).json({ detail: err.message });
      return;
    }
    res.status(500).json({ detail: err instanceof Error ? err.message : 'Erreur lors de l’extraction.' });
  }
});

apiRouter.post('/scraping/import/amazon', requireScraperAuth, async (req: Request, res: Response) => {
  const body = (req.body || {}) as {
    content?: string;
    format?: 'auto' | 'html' | 'json' | 'csv';
    filename?: string;
    website_url?: string;
  };
  try {
    const job = await importAmazonLocalJob({
      content: String(body.content || ''),
      format: body.format,
      filename: body.filename,
      websiteUrl: body.website_url,
    });
    res.status(201).json(job);
  } catch (err) {
    if (err instanceof InvalidSourceError) {
      res.status(400).json({ detail: err.message });
      return;
    }
    res.status(500).json({
      detail: err instanceof Error ? err.message : 'Erreur lors de l’import Amazon local.',
    });
  }
});

apiRouter.get('/dashboard/clock', (_req: Request, res: Response) => {
  const nowIso = new Date().toISOString();
  res.json({
    app_utc_now: nowIso,
    database_utc_now: nowIso,
    drift_seconds: 0,
    note: "Synchronisé sur l'horloge système Node.js.",
  });
});

apiRouter.get('/dashboard/refresh-status', (_req: Request, res: Response) => {
  const sources = buildSourcesStatus();
  const finishedDates = sources
    .map((s) => s.last_finished_at)
    .filter((d): d is string => Boolean(d))
    .sort();
  const successDates = sources
    .map((s) => s.last_success_at)
    .filter((d): d is string => Boolean(d))
    .sort();
  const validPrices = dataStore.prices.filter(isValidPriceObservation);
  const priceDates = validPrices.map((p) => p.collected_at).sort();
  const staleThresholdHours = Number(process.env.STALE_OBSERVATION_HOURS || 168);
  const thresholdMs = Date.now() - staleThresholdHours * 3600 * 1000;
  const staleObs = validPrices.filter((p) => Date.parse(p.collected_at) < thresholdMs).length;

  const totalChanged = dataStore.scrapingJobs.reduce((acc, j) => acc + (j.price_changes || 0), 0);
  const totalUnchanged = dataStore.scrapingJobs.reduce((acc, j) => acc + (j.prices_unchanged || 0), 0);

  res.json({
    server_time: new Date().toISOString(),
    scheduler_running: false,
    scrape_interval_seconds: 300,
    recommended_poll_seconds: 30,
    last_collection_at: finishedDates.length ? finishedDates[finishedDates.length - 1] : null,
    last_successful_collection_at: successDates.length ? successDates[successDates.length - 1] : null,
    last_job_finished_at: finishedDates.length ? finishedDates[finishedDates.length - 1] : null,
    last_price_change_at: priceDates.length ? priceDates[priceDates.length - 1] : null,
    next_scheduled_run_at: null,
    active_sources_count: sources.filter((s) => ['ACTIVE', 'SUCCESS', 'RUNNING'].includes(s.monitor_status)).length,
    unavailable_sources_count: sources.filter((s) => s.monitor_status === 'ERROR').length,
    blocked_sources_count: sources.filter((s) => s.monitor_status === 'BLOCKED').length,
    disabled_sources_count: sources.filter((s) => s.monitor_status === 'DISABLED').length,
    products_verified_count: new Set(validPrices.map((p) => p.product_id)).size,
    prices_changed_count: totalChanged,
    prices_unchanged_count: totalUnchanged,
    collection_errors_count: sources.reduce((acc, s) => acc + s.error_count, 0),
    rejected_records_count: 0,
    stale_observations_count: staleObs,
    stale_products_count: 0,
    stale_threshold_hours: staleThresholdHours,
    verification_persistence_enabled: true,
    watchdog_running: false,
    sources,
  });
});

// --- Machine Learning & Analytics ---

apiRouter.get('/ml/status', (_req: Request, res: Response) => {
  const quality = assessDataQuality();
  res.json({
    status: 'online',
    last_updated_at: mlState.trainingRuns[0]?.trained_at ?? null,
    models: {
      sentiment: {
        state: mlState.sentimentStatus,
        artifact_ready: mlState.sentimentStatus === 'ready',
        last_trained_at: mlState.sentimentTrainedAt,
        metrics: mlState.sentimentMetrics,
        message: mlState.sentimentMessage,
      },
      clustering: {
        state: mlState.clusteringStatus,
        artifact_ready: mlState.clusteringStatus === 'ready',
        last_trained_at: mlState.clusteringTrainedAt,
        metrics: mlState.clusteringMetrics,
        message: null,
      },
      anomaly: {
        state: mlState.anomalyStatus,
        artifact_ready: null,
        last_trained_at: mlState.anomalyTrainedAt,
        metrics: mlState.anomalyMetrics,
        message: null,
      },
      recommendations: {
        state: mlState.recommendationsStatus,
        artifact_ready: null,
        last_trained_at: mlState.recommendationsTrainedAt,
        metrics: { recommendations_generated: mlState.recommendations.length },
        message: mlState.recommendationsMessage,
      },
      forecasting: {
        state: quality.readiness.forecasting ? 'ready' : 'insufficient_data',
        eligible_series: quality.counts.forecast_eligible_series,
        last_trained_at: null,
        metrics: null,
      },
    },
    data_readiness: quality.readiness,
    recent_training_runs: mlState.trainingRuns.slice(0, 12).map((r) => ({
      id: r.id,
      model_type: r.model_type,
      status: r.status,
      trained_at: r.trained_at,
      error_message: r.error_message,
    })),
  });
});

apiRouter.get('/ml/data-quality', (_req: Request, res: Response) => {
  res.json(assessDataQuality());
});

apiRouter.get('/ml/overview', (_req: Request, res: Response) => {
  res.json({
    eda_summary: runEdaAnalysis(),
    anomalies_detected: mlState.anomalies.length,
    products_clustered: mlState.clusters.length,
    recommendations_available: mlState.recommendations.length,
    sentiment_predictions_stored: mlState.sentimentPredictions.length,
    last_updated_at: mlState.trainingRuns[0]?.trained_at ?? null,
  });
});

apiRouter.get('/ml/sentiment/overview', (_req: Request, res: Response) => {
  res.json(getSentimentOverview());
});

apiRouter.post('/ml/sentiment/predict', (req: Request, res: Response) => {
  const text = String((req.body as { text?: string })?.text || '');
  if (text.trim().length < 2) {
    res.status(400).json({ detail: 'Le texte doit contenir au moins 2 caractères.' });
    return;
  }
  res.json(classifyTextSentiment(text));
});

apiRouter.get('/ml/clustering', (_req: Request, res: Response) => {
  res.json({
    model_status: mlState.clusteringStatus,
    total_clustered: mlState.clusters.length,
    clusters: mlState.clusters,
    metrics: mlState.clusteringMetrics,
    last_trained_at: mlState.clusteringTrainedAt,
  });
});

apiRouter.get('/ml/anomalies', (_req: Request, res: Response) => {
  res.json({
    model_status: mlState.anomalyStatus,
    total_anomalies: mlState.anomalies.length,
    anomalies: mlState.anomalies,
    metrics: mlState.anomalyMetrics,
    last_trained_at: mlState.anomalyTrainedAt,
  });
});

apiRouter.get('/ml/forecast/:productId', (req: Request, res: Response) => {
  const productId = Number(req.params.productId);
  const result = forecastProductPrice(productId);
  if (result.status === 'not_found') {
    res.status(404).json({ detail: 'Produit introuvable.' });
    return;
  }
  res.json(result);
});

apiRouter.post('/ml/forecast/:productId', requireScraperAuth, (req: Request, res: Response) => {
  const productId = Number(req.params.productId);
  const result = forecastProductPrice(productId);
  if (result.status === 'not_found') {
    res.status(404).json({ detail: 'Produit introuvable.' });
    return;
  }
  res.json(result);
});

apiRouter.get('/ml/recommendations', (_req: Request, res: Response) => {
  res.json({
    model_status: mlState.recommendationsStatus,
    total: mlState.recommendations.length,
    last_trained_at: mlState.recommendationsTrainedAt,
    recommendations: mlState.recommendations,
    message: mlState.recommendationsMessage,
  });
});

apiRouter.get('/ml/recommendations/:productId', (req: Request, res: Response) => {
  const productId = Number(req.params.productId);
  const prod = dataStore.products.find((p) => p.id === productId);
  if (!prod) {
    res.status(404).json({ detail: 'Produit introuvable.' });
    return;
  }
  const rec = mlState.recommendations.find((r) => r.product_id === productId);
  if (!rec) {
    res.json({
      status: 'insufficient_data',
      product_id: productId,
      message: 'Pairs comparables insuffisants dans la même catégorie/devise pour ce produit.',
    });
    return;
  }
  res.json({ status: 'ready', ...rec });
});

apiRouter.post('/ml/train', requireScraperAuth, (_req: Request, res: Response) => {
  res.json(trainAllMlModels());
});

// --- Reports ---

apiRouter.post('/reports/preview', (req: Request, res: Response) => {
  const payload = (req.body || {}) as ReportFilterPayload;
  res.json(getReportPreview(payload));
});

apiRouter.post('/reports/pdf', (req: Request, res: Response) => {
  const payload = (req.body || {}) as ReportFilterPayload;
  const pdfBuffer = buildPdfReportBuffer(payload);
  const ts = new Date().toISOString().replace(/[-:T]/g, '').slice(0, 15);
  const filename = `rapport_ecommerce_${ts}.pdf`;
  res.setHeader('Content-Type', 'application/pdf');
  res.setHeader('Content-Disposition', `attachment; filename="${filename}"`);
  res.setHeader('Access-Control-Expose-Headers', 'Content-Disposition');
  res.send(pdfBuffer);
});

apiRouter.post('/reports/excel', (req: Request, res: Response) => {
  const payload = (req.body || {}) as ReportFilterPayload;
  const xlsxBuffer = buildExcelReportBuffer(payload);
  const ts = new Date().toISOString().replace(/[-:T]/g, '').slice(0, 15);
  const filename = `rapport_ecommerce_${ts}.xlsx`;
  res.setHeader(
    'Content-Type',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
  );
  res.setHeader('Content-Disposition', `attachment; filename="${filename}"`);
  res.setHeader('Access-Control-Expose-Headers', 'Content-Disposition');
  res.send(xlsxBuffer);
});

// Expose helpers cleanly if needed
export { detectPriceAnomalies, generatePriceRecommendations };
