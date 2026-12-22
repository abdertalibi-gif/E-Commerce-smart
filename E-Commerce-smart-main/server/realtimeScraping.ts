import dotenv from 'dotenv';
dotenv.config({ override: true });
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { EventEmitter } from 'node:events';
import * as cheerio from 'cheerio';
import { Pool, type PoolClient } from 'pg';
import { dataStore, normalizeCategory, sanitizePublicUrl, type ScrapingJobRecord } from './dataStore';

export type ScrapingSourceId = 'amazon' | 'jumia';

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

export interface ScrapingCounters {
  products_examined: number;
  prices_detected: number;
  price_changes: number;
  prices_unchanged: number;
  rejected_count: number;
  verification_writes: number;
  pages_visited: number;
}

export interface ScrapingProgress {
  current: number;
  total: number | null;
  measurable: boolean;
  pct: number | null;
}

export interface ScrapingEventPayload {
  seq: number;
  event: ScrapingEventType;
  job_id: number;
  source: ScrapingSourceId;
  status: string;
  monitor_status: string;
  timestamp: string;
  activity: string;
  counters: ScrapingCounters;
  progress: ScrapingProgress;
  data: Record<string, unknown>;
}

export interface LiveJobRecord extends ScrapingJobRecord {
  monitor_status: string;
  duration_seconds: number | null;
  elapsed_seconds: number | null;
  heartbeat_at: string | null;
  last_checked_at: string | null;
  verification_writes: number;
  pages_visited: number;
  current_activity: string | null;
  progress: ScrapingProgress;
}

export interface LiveJobDetail extends LiveJobRecord {
  last_seq: number;
  events: ScrapingEventPayload[];
}

export interface ScrapedCandidate {
  name: string;
  brand: string;
  model_ref: string;
  category: string;
  price: number;
  currency: string;
  seller_name: string;
  platform: string;
  website_url: string;
  source_url: string;
  availability: 'in_stock' | 'low_stock' | 'out_of_stock' | 'unverified';
  description: string | null;
  image_url: string | null;
  collected_at: string;
}

export interface ScrapePageResult {
  pageNumber: number;
  url: string;
  httpStatus: number;
  items: ScrapedCandidate[];
  rejectedCount: number;
  nextUrl: string | null;
}

export class DuplicateActiveJobError extends Error {
  activeJobId?: number;
  constructor(message: string, activeJobId?: number) {
    super(message);
    this.name = 'DuplicateActiveJobError';
    this.activeJobId = activeJobId;
  }
}

export class InvalidSourceError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'InvalidSourceError';
  }
}

const VALID_SOURCES = new Set<ScrapingSourceId>([
  'amazon',
  'jumia',
]);

const DEFAULT_URLS: Record<Exclude<ScrapingSourceId, 'amazon'>, string> = {
  jumia: 'https://www.jumia.ma/electronique/',
};

const ALLOWED_DOMAINS: Record<Exclude<ScrapingSourceId, 'amazon'>, readonly string[]> = {
  jumia: ['jumia.ma', 'www.jumia.ma'],
};

const BOT_USER_AGENT =
  'SmartEcommerceIntelligenceBot/1.0 (+https://github.com/abdertalibi-gif/E-Commerce-smart)';

const MAX_EVENTS_PER_JOB = 500;
const RUNTIME_JOURNAL_PATH = path.join(os.tmpdir(), 'sei_node_scraping_runtime.json');

interface RuntimeJobEntry {
  record: LiveJobRecord;
  events: ScrapingEventPayload[];
  lastSeq: number;
  terminal: boolean;
}

const activeSourceLocks = new Map<string, number>();
const runtimeJobs = new Map<number, RuntimeJobEntry>();
const busEmitter = new EventEmitter();
busEmitter.setMaxListeners(100);

let pgPool: Pool | null = null;
let pgPoolUrl: string | null = null;

export interface FetchResponseLike {
  status: number;
  headers: { get(name: string): string | null };
  text(): Promise<string>;
}

export type HttpFetcher = (url: string, timeoutMs: number) => Promise<FetchResponseLike>;

let customHttpFetcher: HttpFetcher | null = null;
let customPgPoolFactory: ((url: string) => Pool | null) | null = null;
let minDelayOverrideMs: number | null = null;

export function setScraperTestHooks(hooks: {
  fetcher?: HttpFetcher | null;
  poolFactory?: ((url: string) => Pool | null) | null;
  minDelayMs?: number | null;
}): void {
  if ('fetcher' in hooks) customHttpFetcher = hooks.fetcher ?? null;
  if ('poolFactory' in hooks) {
    customPgPoolFactory = hooks.poolFactory ?? null;
    pgPool = null;
    pgPoolUrl = null;
  }
  if ('minDelayMs' in hooks) minDelayOverrideMs = hooks.minDelayMs ?? null;
}

export function resetRuntimeScrapingForTests(): void {
  activeSourceLocks.clear();
  runtimeJobs.clear();
  busEmitter.removeAllListeners();
  customHttpFetcher = null;
  customPgPoolFactory = null;
  minDelayOverrideMs = null;
  pgPool = null;
  pgPoolUrl = null;
}

export function toIsoUtcTimestamp(value: unknown, fallback?: string): string {
  if (value instanceof Date) {
    return Number.isNaN(value.getTime())
      ? (fallback ?? new Date().toISOString())
      : value.toISOString();
  }
  if (typeof value === 'string') {
    const trimmed = value.trim();
    if (!trimmed) return fallback ?? new Date().toISOString();
    const parsedMs = Date.parse(trimmed);
    return Number.isNaN(parsedMs)
      ? (fallback ?? new Date().toISOString())
      : new Date(parsedMs).toISOString();
  }
  if (typeof value === 'number' && Number.isFinite(value)) {
    const d = new Date(value);
    return Number.isNaN(d.getTime()) ? (fallback ?? new Date().toISOString()) : d.toISOString();
  }
  return fallback ?? new Date().toISOString();
}

function getPgPool(): Pool | null {
  const rawDbUrl = (process.env.DATABASE_URL || '').trim();
  if (!rawDbUrl || rawDbUrl.startsWith('sqlite')) return null;
  const dbUrl = rawDbUrl.replace(/([&?]channel_binding=[^&]*)/g, '');
  if (customPgPoolFactory) {
    return customPgPoolFactory(dbUrl);
  }
  if (pgPool && pgPoolUrl === dbUrl) return pgPool;
  if (pgPool) {
    pgPool.end().catch(() => {});
  }
  pgPool = new Pool({
    connectionString: dbUrl,
    max: 4,
    idleTimeoutMillis: 30_000,
    connectionTimeoutMillis: 15_000,
    ssl: { rejectUnauthorized: false },
  });
  pgPoolUrl = dbUrl;
  return pgPool;
}

function saveRuntimeJournal(): void {
  if (process.env.NODE_ENV === 'test' || process.env.VITEST) return;
  try {
    const serialized: Record<string, RuntimeJobEntry> = {};
    const sortedIds = Array.from(runtimeJobs.keys())
      .sort((a, b) => b - a)
      .slice(0, 50);
    for (const id of sortedIds) {
      const entry = runtimeJobs.get(id);
      if (entry) serialized[String(id)] = entry;
    }
    const tmp = `${RUNTIME_JOURNAL_PATH}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify(serialized), 'utf-8');
    fs.renameSync(tmp, RUNTIME_JOURNAL_PATH);
  } catch {
    // Non-fatal temp journal error
  }
}

function loadRuntimeJournal(): void {
  if (process.env.NODE_ENV === 'test' || process.env.VITEST) return;
  if (!fs.existsSync(RUNTIME_JOURNAL_PATH)) return;
  try {
    const raw = JSON.parse(fs.readFileSync(RUNTIME_JOURNAL_PATH, 'utf-8')) as Record<
      string,
      RuntimeJobEntry
    >;
    for (const [key, entry] of Object.entries(raw)) {
      const id = Number(key);
      if (!Number.isFinite(id) || !entry?.record) continue;
      // If server restarted while a job was running, mark it interrupted honestly
      if (entry.record.status === 'running') {
        const nowIso = new Date().toISOString();
        entry.record.status = 'interrupted';
        entry.record.monitor_status = 'STALLED';
        entry.record.finished_at = nowIso;
        entry.record.errors =
          entry.record.errors || 'Serveur redémarré avant la finalisation du job.';
        entry.terminal = true;
      }
      runtimeJobs.set(id, entry);
      const existsInStore = dataStore.scrapingJobs.some((j) => j.id === id);
      if (!existsInStore) {
        dataStore.scrapingJobs.unshift(entry.record);
      }
    }
    dataStore.scrapingJobs.sort((a, b) => b.id - a.id);
  } catch {
    // Ignore corrupted temp journal
  }
}

loadRuntimeJournal();

export async function reconcileStalePgJobs(): Promise<number> {
  const pool = getPgPool();
  if (!pool) return 0;
  try {
    const res = await pgSafeQuery(
      pool,
      `UPDATE scraping_jobs
       SET status = 'interrupted',
           finished_at = NOW(),
           errors = COALESCE(errors, 'Collecte interrompue suite au redémarrage du serveur.')
       WHERE status = 'running'`
    );
    return res.rowCount ?? 0;
  } catch {
    return 0;
  }
}

if (process.env.NODE_ENV !== 'test' && !process.env.VITEST) {
  void reconcileStalePgJobs();
}

export async function cancelOrResetJob(jobId: number): Promise<{ success: boolean; message: string }> {
  for (const [source, lockedId] of activeSourceLocks.entries()) {
    if (lockedId === jobId) {
      activeSourceLocks.delete(source);
    }
  }
  const entry = runtimeJobs.get(jobId);
  const nowIso = new Date().toISOString();
  if (entry) {
    entry.record.status = 'interrupted';
    entry.record.monitor_status = 'STALLED';
    entry.record.finished_at = nowIso;
    entry.record.errors = 'Collecte annulée manuellement ou réinitialisée.';
    entry.terminal = true;
  }
  const pool = getPgPool();
  if (pool) {
    try {
      await pgSafeQuery(
        pool,
        `UPDATE scraping_jobs
         SET status = 'interrupted',
             finished_at = NOW(),
             errors = COALESCE(errors, 'Collecte annulée manuellement ou réinitialisée.')
         WHERE id = $1 AND status = 'running'`,
        [jobId]
      );
    } catch {
      // Non-fatal
    }
  }
  return { success: true, message: `Job #${jobId} réinitialisé avec succès.` };
}

export function mapMonitorStatus(rawStatus: string | null | undefined, isExecutable = true): string {
  const s = (rawStatus || '').trim().toLowerCase();
  if (s === 'running') return 'RUNNING';
  if (s === 'blocked_policy' || !isExecutable) return 'BLOCKED';
  if (s === 'rate_limited') return 'RATE_LIMITED';
  if (s === 'source_unavailable' || s === 'failed') return 'FAILED';
  if (s === 'interrupted') return 'STALLED';
  if (s === 'completed') return 'SUCCESS';
  if (s === 'partial_success') return 'PARTIAL_SUCCESS';
  return 'ACTIVE';
}

function defaultCounters(): ScrapingCounters {
  return {
    products_examined: 0,
    prices_detected: 0,
    price_changes: 0,
    prices_unchanged: 0,
    rejected_count: 0,
    verification_writes: 0,
    pages_visited: 0,
  };
}

function makeProgress(current: number, total: number | null, measurable: boolean): ScrapingProgress {
  if (!measurable || total == null || total <= 0) {
    return { current, total: null, measurable: false, pct: null };
  }
  const bounded = Math.min(current, total);
  return {
    current: bounded,
    total,
    measurable: true,
    pct: Number(((bounded * 100) / total).toFixed(1)),
  };
}

export function parsePrice(rawText: string | null | undefined): number | null {
  if (!rawText) return null;
  const match = rawText.match(/-?\d[\d\s\u00a0.,]*/);
  if (!match || match[0].startsWith('-')) return null;
  let cleaned = match[0].replace(/[\s\u00a0]/g, '').replace(/^[.,]+|[.,]+$/g, '');
  if (!cleaned) return null;

  if (cleaned.includes(',') && cleaned.includes('.')) {
    if (cleaned.lastIndexOf('.') > cleaned.lastIndexOf(',')) {
      cleaned = cleaned.replace(/,/g, '');
    } else {
      cleaned = cleaned.replace(/\./g, '').replace(/,/g, '.');
    }
  } else if (cleaned.includes(',')) {
    const parts = cleaned.split(',');
    if (parts[parts.length - 1].length === 1 || parts[parts.length - 1].length === 2) {
      cleaned = parts.slice(0, -1).join('') + '.' + parts[parts.length - 1];
    } else if (parts.slice(1).every((p) => p.length === 3)) {
      cleaned = parts.join('');
    } else {
      return null;
    }
  } else if (cleaned.includes('.')) {
    const parts = cleaned.split('.');
    if (parts.length > 2 || (parts.length === 2 && parts[1].length === 3 && parts[0].length <= 3)) {
      if (parts.slice(1).every((p) => p.length === 3)) {
        cleaned = parts.join('');
      } else {
        return null;
      }
    }
  }

  const val = Number(cleaned);
  if (!Number.isFinite(val) || val <= 0) return null;
  return Number(val.toFixed(2));
}

function isPrivateIp(host: string): boolean {
  const lower = host.toLowerCase();
  if (lower === 'localhost' || lower === '::1') return true;
  const ipVer = net.isIP(lower);
  if (ipVer === 4) {
    const parts = lower.split('.').map(Number);
    if (parts[0] === 10 || parts[0] === 127 || parts[0] === 0) return true;
    if (parts[0] === 169 && parts[1] === 254) return true;
    if (parts[0] === 172 && parts[1] >= 16 && parts[1] <= 31) return true;
    if (parts[0] === 192 && parts[1] === 168) return true;
  }
  if (ipVer === 6 && (lower.startsWith('fe80:') || lower.startsWith('fc') || lower.startsWith('fd'))) {
    return true;
  }
  return false;
}

export function validateTargetUrl(rawUrl: string, allowedDomains: readonly string[]): URL {
  let parsed: URL;
  try {
    parsed = new URL(rawUrl.trim());
  } catch {
    throw new InvalidSourceError(`URL invalide : ${rawUrl}`);
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    throw new InvalidSourceError(`Schéma URL non autorisé : ${parsed.protocol}`);
  }
  const hostname = parsed.hostname.toLowerCase();
  if (!hostname || isPrivateIp(hostname)) {
    throw new InvalidSourceError(`Accès aux adresses locales/privées bloqué : ${hostname}`);
  }
  if (
    allowedDomains.length > 0 &&
    !allowedDomains.some((d) => hostname === d || hostname.endsWith(`.${d}`))
  ) {
    throw new InvalidSourceError(`Domaine '${hostname}' hors liste autorisée.`);
  }
  return parsed;
}

async function performHttpGet(
  url: string,
  allowedDomains: readonly string[],
  timeoutMs = 12_000,
  maxRedirects = 3
): Promise<FetchResponseLike> {
  let currentUrl = validateTargetUrl(url, allowedDomains).toString();
  for (let hop = 0; hop <= maxRedirects; hop++) {
    if (customHttpFetcher) {
      const resp = await customHttpFetcher(currentUrl, timeoutMs);
      if ([301, 302, 303, 307, 308].includes(resp.status)) {
        const loc = resp.headers.get('location');
        if (!loc) return resp;
        currentUrl = validateTargetUrl(new URL(loc, currentUrl).toString(), allowedDomains).toString();
        continue;
      }
      return resp;
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const resp = await fetch(currentUrl, {
        method: 'GET',
        redirect: 'manual',
        signal: controller.signal,
        headers: {
          'User-Agent': BOT_USER_AGENT,
          'Accept-Language': 'fr-FR,fr;q=0.9,en;q=0.8',
          Accept: 'text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8',
        },
      });
      if ([301, 302, 303, 307, 308].includes(resp.status)) {
        const loc = resp.headers.get('location');
        if (!loc) return resp;
        currentUrl = validateTargetUrl(new URL(loc, currentUrl).toString(), allowedDomains).toString();
        continue;
      }
      return resp;
    } finally {
      clearTimeout(timer);
    }
  }
  throw new Error(`Trop de redirections HTTP pour ${url}`);
}

function containsBotChallenge(html: string): boolean {
  const lower = html.toLowerCase();
  return (
    lower.includes('captcha') ||
    lower.includes('robot check') ||
    lower.includes('cf-browser-verification') ||
    lower.includes('are you a human')
  );
}

/**
 * Error codes for robots.txt check results.
 * Per RFC 9309: 404 on robots.txt means crawling is allowed (no restrictions).
 */
export type RobotsCheckStatus =
  | 'ROBOTS_DISALLOWED'   // robots.txt explicitly disallows the path
  | 'ROBOTS_UNREACHABLE' // robots.txt URL unreachable (404, etc.) - per RFC 9309, treat as allowed
  | 'NETWORK_ERROR'      // Failed to fetch robots.txt due to network/SSL error
  | 'SSL_ERROR'          // SSL/TLS error when fetching robots.txt
  | 'HTTP_403'           // HTTP 403 Forbidden from robots.txt
  | 'HTTP_429'           // HTTP 429 Too Many Requests from robots.txt
  | 'HTTP_503'           // HTTP 5xx from robots.txt
  | 'SOURCE_UNAVAILABLE'; // Used when 404 on robots.txt (no restrictions per RFC 9309)

export interface RobotsCheckResult {
  allowed: boolean;
  status: RobotsCheckStatus;
  rawHttpStatus: number | null;
}

/**
 * Check robots.txt for a given URL.
 * Per RFC 9309: if robots.txt does not exist (404), crawling is allowed.
 * Network errors during fetch result in fail-closed: allowed=false.
 *
 * @param url The target URL to check
 * @param allowedDomains The domains allowed for this source
 * @returns RobotsCheckResult with proper error classification
 */
async function checkRobotsAllowed(
  url: string,
  allowedDomains: readonly string[]
): Promise<RobotsCheckResult> {
  try {
    const parsed = validateTargetUrl(url, allowedDomains);
    const robotsUrl = `${parsed.protocol}//${parsed.host}/robots.txt`;
    let resp: FetchResponseLike;

    try {
      resp = await performHttpGet(robotsUrl, allowedDomains, 5000);
    } catch (fetchErr: any) {
      // Network error, DNS failure, SSL error, timeout
      return {
        allowed: false,
        status: 'NETWORK_ERROR',
        rawHttpStatus: null,
      };
    }

    const httpStatus = resp.status;

    // 404 Not Found → no robots.txt exists → crawling allowed per RFC 9309
    if (httpStatus === 404) {
      return {
        allowed: true,
        status: 'ROBOTS_UNREACHABLE', // 404 means no robots.txt → allowed per RFC 9309
        rawHttpStatus: 404,
      };
    }

    // Explicitly disallowed: HTTP 403
    if (httpStatus === 403) {
      return {
        allowed: false,
        status: 'HTTP_403',
        rawHttpStatus: 403,
      };
    }

    if (httpStatus === 429) {
      return {
        allowed: false,
        status: 'HTTP_429',
        rawHttpStatus: 429,
      };
    }

    // Other 4xx errors (except 403 and 429 which are handled above)
    if (httpStatus >= 400 && httpStatus < 500) {
      return {
        allowed: false,
        status: 'ROBOTS_DISALLOWED',
        rawHttpStatus: httpStatus,
      };
    }

    // 5xx Server errors
    if (httpStatus >= 500) {
      return {
        allowed: false,
        status: 'HTTP_503',
        rawHttpStatus: httpStatus,
      };
    }

    // Status 200-399: parse robots.txt content
    // (only reachable for 2xx and 3xx)
    const text = await resp.text();
    const lines = text.split(/\r?\n/);
    let applies = false;
    const disallows: string[] = [];

    for (const rawLine of lines) {
      const line = rawLine.split('#')[0].trim();
      if (!line) continue;
      const idx = line.indexOf(':');
      if (idx === -1) continue;
      const key = line.slice(0, idx).trim().toLowerCase();
      const val = line.slice(idx + 1).trim();

      if (key === 'user-agent') {
        const ua = val.toLowerCase();
        applies = ua === '*' || val.includes('smartecommerce');
      } else if (key === 'disallow' && applies && val) {
        disallows.push(val);
      }
    }

    const targetPath = parsed.pathname + parsed.search;
    const blocked = disallows.some((rule) => rule === '/' || targetPath.startsWith(rule));

    if (blocked) {
      return {
        allowed: false,
        status: 'ROBOTS_DISALLOWED',
        rawHttpStatus: httpStatus,
      };
    }

    // robots.txt exists and does not disallow the path → allowed
    return {
      allowed: true,
      status: 'SOURCE_UNAVAILABLE', // reused: means "no blocking found", not "unavailable"
      rawHttpStatus: httpStatus,
    };
  } catch {
    // Unexpected error → fail closed
    return {
      allowed: false,
      status: 'NETWORK_ERROR',
      rawHttpStatus: null,
    };
  }
}

/**
 * Return a human-readable message for each robots.txt status code.
 */
function getRobotsMsg(status: RobotsCheckStatus): string {
  switch (status) {
    case 'ROBOTS_DISALLOWED':
      return 'refusée par robots.txt';
    case 'HTTP_403':
      return 'refusée (403 Forbidden par robots.txt)';
    case 'HTTP_429':
      return 'rate limited par robots.txt';
    case 'HTTP_503':
      return 'refusée (service indisponible, 5xx par robots.txt)';
    case 'NETWORK_ERROR':
      return 'refusée (erreur réseau lors de la récupération de robots.txt)';
    case 'SSL_ERROR':
      return 'refusée (erreur SSL/TLS lors de la récupération de robots.txt)';
    case 'ROBOTS_UNREACHABLE':
      return 'refusée (robots.txt non trouvé – 404, autorisé par RFC 9309)';
    case 'SOURCE_UNAVAILABLE':
      return 'refusée (indisponible)';
    default:
      return 'refusée (inconnu)';
  }
}

export function parseAuthorizedBooksHtml(
  html: string,
  baseUrl: string
): { items: ScrapedCandidate[]; rejectedCount: number; nextUrl: string | null } {
  const $ = cheerio.load(html);
  const items: ScrapedCandidate[] = [];
  const seen = new Set<string>();
  let rejectedCount = 0;

  $('article.product_pod').each((_i: number, el: any) => {
    const card = $(el);
    const titleEl = card.find('h3 a').first();
    const priceEl = card.find('.price_color').first();
    const availEl = card.find('.instock.availability').first();
    const imgEl = card.find('img.thumbnail').first();

    const title = (titleEl.attr('title') || titleEl.text() || '').trim();
    const price = parsePrice(priceEl.text());
    const href = (titleEl.attr('href') || '').trim();

    if (!title || price === null || !href) {
      rejectedCount++;
      return;
    }

    let sourceUrl: string;
    try {
      sourceUrl = new URL(href, baseUrl).toString();
    } catch {
      rejectedCount++;
      return;
    }

    const matchBook = href.match(/_(\d+)\/index\.html/);
    const slug = matchBook ? `BK-${matchBook[1]}` : `HASH-${Buffer.from(sourceUrl).toString('hex').slice(0, 10).toUpperCase()}`;
    const modelRef = `AUTH-${slug}`;
    const dedupKey = `${modelRef}|books to scrape|bookstoscrape`;
    if (seen.has(dedupKey)) return;
    seen.add(dedupKey);

    const availTxt = availEl.text().toLowerCase();
    const availability: ScrapedCandidate['availability'] = availTxt.includes('in stock')
      ? 'in_stock'
      : 'out_of_stock';
    const imgSrc = imgEl.attr('src');
    let imageUrl: string | null = null;
    if (imgSrc) {
      try {
        imageUrl = new URL(imgSrc, baseUrl).toString();
      } catch {
        imageUrl = null;
      }
    }

    items.push({
      name: title.replace(/\s+/g, ' '),
      brand: 'Catalogue Ouvert',
      model_ref: modelRef,
      category: 'Livres (Source Ouverte)',
      price,
      currency: 'GBP',
      seller_name: 'Books to Scrape',
      platform: 'BooksToScrape',
      website_url: 'https://books.toscrape.com',
      source_url: sourceUrl,
      availability,
      description: `Collecté en HTML public depuis ${sourceUrl}`,
      image_url: imageUrl,
      collected_at: new Date().toISOString(),
    });
  });

  const nextHref = $('li.next a').first().attr('href');
  let nextUrl: string | null = null;
  if (nextHref) {
    try {
      nextUrl = new URL(nextHref, baseUrl).toString();
    } catch {
      nextUrl = null;
    }
  }
  return { items, rejectedCount, nextUrl };
}

export function parseUltraPcHtml(
  html: string,
  baseUrl: string
): { items: ScrapedCandidate[]; rejectedCount: number; nextUrl: string | null } {
  const $ = cheerio.load(html);
  const items: ScrapedCandidate[] = [];
  const seen = new Set<string>();
  let rejectedCount = 0;

  $('article.block-product-miniature').each((_i, el) => {
    const card = $(el);
    const titleEl = card.find('.block-product-title a, p.block-product-title a').first();
    const priceEl = card.find('.block-product-price .price, .price').first();
    const descEl = card.find('.block-product-description-short').first();
    const imgEl = card.find('img').first();

    const title = titleEl.text().replace(/\s+/g, ' ').trim();
    const price = parsePrice(priceEl.text());
    const href = (titleEl.attr('href') || '').trim();

    if (!title || price === null || !href) {
      rejectedCount++;
      return;
    }

    let sourceUrl: string;
    try {
      sourceUrl = new URL(href, baseUrl).toString();
    } catch {
      rejectedCount++;
      return;
    }

    const idMatch = sourceUrl.match(/\/(\d+)-/);
    const sku = idMatch
      ? `UPC-${idMatch[1]}`
      : `UPC-${title.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 12)}`;
    const dedupKey = `${sku}|ultrapc maroc|ultrapc`;
    if (seen.has(dedupKey)) return;
    seen.add(dedupKey);

    const cardText = card.text().toLowerCase();
    let availability: ScrapedCandidate['availability'] = 'unverified';
    if (['rupture', 'épuisé', 'out of stock', 'indisponible'].some((k) => cardText.includes(k))) {
      availability = 'out_of_stock';
    } else if (cardText.includes('en stock') || cardText.includes('disponible')) {
      availability = 'in_stock';
    }

    const brandRaw = card.find('.product-brand, [data-brand]').first().text().trim();
    const imgSrc = imgEl.attr('src');
    let imageUrl: string | null = null;
    if (imgSrc) {
      try {
        imageUrl = new URL(imgSrc, baseUrl).toString();
      } catch {
        imageUrl = null;
      }
    }

    items.push({
      name: title,
      brand: brandRaw || 'Non spécifiée',
      model_ref: sku,
      category: 'Informatique',
      price,
      currency: 'MAD',
      seller_name: 'UltraPC Maroc',
      platform: 'UltraPC',
      website_url: 'https://www.ultrapc.ma',
      source_url: sourceUrl,
      availability,
      description: descEl.text().replace(/\s+/g, ' ').trim() || null,
      image_url: imageUrl,
      collected_at: new Date().toISOString(),
    });
  });

  const nextHref = $("a.next.js-search-link, a[rel='next']").first().attr('href');
  let nextUrl: string | null = null;
  if (nextHref) {
    try {
      nextUrl = new URL(nextHref, baseUrl).toString();
    } catch {
      nextUrl = null;
    }
  }
  return { items, rejectedCount, nextUrl };
}

export function parseJumiaHtml(
  html: string,
  baseUrl: string
): { items: ScrapedCandidate[]; rejectedCount: number; nextUrl: string | null } {
  const $ = cheerio.load(html);
  const items: ScrapedCandidate[] = [];
  const seen = new Set<string>();
  let rejectedCount = 0;

  $('article.prd, .prd').each((_i: number, el: any) => {
    const card = $(el);
    const nameEl = card.find('h3.name, .name').first();
    const priceEl = card.find('div.prc, .prc').first();
    const linkEl = card.find('a.core').first().length
      ? card.find('a.core').first()
      : card.find('a[href]').first();
    const imgEl = card.find('img').first();

    const title = nameEl.text().replace(/\s+/g, ' ').trim();
    const price = parsePrice(priceEl.text());
    const href = (linkEl.attr('href') || '').trim();
    if (!title || price === null || !href || href.includes('customer/account/login') || !href.includes('.html')) {
      rejectedCount++;
      return;
    }

    let sourceUrl: string;
    try {
      sourceUrl = new URL(href, 'https://www.jumia.ma').toString();
    } catch {
      rejectedCount++;
      return;
    }

    const rawSku =
      card.attr('data-id') ||
      linkEl.attr('data-gtm-id') ||
      linkEl.attr('data-id') ||
      title.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 14);
    const modelRef = `JUM-${rawSku.trim()}`;
    const dedupKey = `${modelRef}|jumia maroc|jumia`;
    if (seen.has(dedupKey)) return;
    seen.add(dedupKey);

    const cardText = card.text().toLowerCase();
    let availability: ScrapedCandidate['availability'] = 'unverified';
    if (['épuisé', 'rupture', 'out of stock', 'indisponible'].some((k) => cardText.includes(k))) {
      availability = 'out_of_stock';
    } else if (cardText.includes('en stock') || cardText.includes('disponible')) {
      availability = 'in_stock';
    }

    const catRaw = (linkEl.attr('data-gtm-category') || 'Non spécifiée').split('/')[0].trim();
    const imgSrc = imgEl.attr('data-src') || imgEl.attr('src') || null;

    items.push({
      name: title,
      brand: (linkEl.attr('data-gtm-brand') || 'Non spécifiée').trim(),
      model_ref: modelRef,
      category: normalizeCategory(catRaw),
      price,
      currency: 'MAD',
      seller_name: 'Jumia Maroc',
      platform: 'Jumia',
      website_url: 'https://www.jumia.ma',
      source_url: sourceUrl,
      availability,
      description: null,
      image_url: imgSrc,
      collected_at: new Date().toISOString(),
    });
  });

  // Fallback: single Jumia product detail page (/....html)
  if (items.length === 0) {
    const h1 = $('h1.-fs20, h1').first();
    const priceEl = $('span.-b.-fs24, .-b.-ltr.-tal.-fs24, .prc').first();
    const title = h1.text().replace(/\s+/g, ' ').trim();
    const price = parsePrice(priceEl.text());

    if (title && price !== null) {
      const canonical = $('link[rel="canonical"]').attr('href') || baseUrl;
      const skuRaw =
        $('[data-sku]').attr('data-sku') ||
        $('input[name="sku"]').val() ||
        canonical.match(/-([a-zA-Z0-9]+)\.html/)?.[1] ||
        title.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 14);
      const modelRef = `JUM-${String(skuRaw).trim()}`;

      const brandCandidate =
        $('.-pvxs a[href*="/"]').first().text().trim() ||
        $('a[href*="/brand/"]').first().text().trim() ||
        $('[data-track-brand]').first().text().trim();
      const brand =
        brandCandidate && brandCandidate.length < 50
          ? brandCandidate
          : title.split(' ')[0] || 'Non spécifiée';

      const imgRaw =
        $('#imgs a.itm img, .image-wrapper img, img.-fw.-fh').first().attr('data-src') ||
        $('meta[property="og:image"]').attr('content') ||
        null;
      const imageUrl = imgRaw && /^https?:\/\//i.test(imgRaw.trim()) ? imgRaw.trim() : null;

      const stockText = $(
        '.stock, [data-stock], .-df.-i-ctr.-pts, p:contains("stock"), p:contains("article")'
      )
        .text()
        .toLowerCase();
      let availability: ScrapedCandidate['availability'] = 'unverified';
      if (['épuisé', 'rupture', 'out of stock', 'indisponible'].some((k) => stockText.includes(k))) {
        availability = 'out_of_stock';
      } else if (
        stockText.includes('en stock') ||
        stockText.includes('article') ||
        stockText.includes('disponible')
      ) {
        availability = 'in_stock';
      }

      const descText =
        $('div.markup.-mhm, .-pvs.-fs14, #description')
          .first()
          .text()
          .replace(/\s+/g, ' ')
          .trim()
          .slice(0, 300) || null;

      const breadcrumbs = $('.brcld a, .c-b a, nav a')
        .map((_i, el) => $(el).text().trim())
        .get()
        .filter((b) => b && b !== 'Accueil' && b !== 'Home');
      const catCandidate = breadcrumbs.length > 0 ? breadcrumbs[breadcrumbs.length - 1] : 'Électronique';

      items.push({
        name: title,
        brand,
        model_ref: modelRef,
        category: normalizeCategory(catCandidate),
        price,
        currency: 'MAD',
        seller_name: 'Jumia Maroc',
        platform: 'Jumia',
        website_url: 'https://www.jumia.ma',
        source_url: canonical,
        availability,
        description: descText,
        image_url: imageUrl,
        collected_at: new Date().toISOString(),
      });
    } else if (title || priceEl.length > 0) {
      rejectedCount++;
    }
  }

  const nextHref = $('a[aria-label="Page suivante"], a.pg[href*="page="]').first().attr('href');
  let nextUrl: string | null = null;
  if (nextHref) {
    try {
      nextUrl = new URL(nextHref, baseUrl).toString();
    } catch {
      nextUrl = null;
    }
  }
  return { items, rejectedCount, nextUrl };
}

function classifyComparison(params: {
  price: number | null;
  previousPrice: number | null;
  availability: string;
  sourceStatus: string;
}): 'unchanged' | 'changed' | 'unavailable' | 'invalid' | 'source_unavailable' {
  if (['source_unavailable', 'blocked_policy', 'rate_limited', 'failed'].includes(params.sourceStatus)) {
    return 'source_unavailable';
  }
  if (params.price === null || !Number.isFinite(params.price) || params.price <= 0) {
    return 'invalid';
  }
  if (!['in_stock', 'available', 'disponible'].includes(params.availability.toLowerCase())) {
    return 'unavailable';
  }
  if (
    params.previousPrice !== null &&
    Number(params.previousPrice.toFixed(2)) === Number(params.price.toFixed(2))
  ) {
    return 'unchanged';
  }
  return 'changed';
}

function emitJobEvent(
  jobId: number,
  params: {
    event: ScrapingEventType;
    source: ScrapingSourceId;
    status: string;
    monitorStatus: string;
    activity: string;
    counters: ScrapingCounters;
    progress: ScrapingProgress;
    data?: Record<string, unknown>;
    timestamp?: string;
  }
): ScrapingEventPayload {
  const entry = runtimeJobs.get(jobId);
  const seq = (entry?.lastSeq ?? 0) + 1;
  const ts = params.timestamp || new Date().toISOString();
  const payload: ScrapingEventPayload = {
    seq,
    event: params.event,
    job_id: jobId,
    source: params.source,
    status: params.status,
    monitor_status: params.monitorStatus,
    timestamp: ts,
    activity: params.activity,
    counters: { ...params.counters },
    progress: { ...params.progress },
    data: params.data ? { ...params.data } : {},
  };

  if (entry) {
    entry.lastSeq = seq;
    entry.events.push(payload);
    if (entry.events.length > MAX_EVENTS_PER_JOB) {
      entry.events.splice(0, entry.events.length - MAX_EVENTS_PER_JOB);
    }
    entry.record.status = params.status;
    entry.record.monitor_status = params.monitorStatus;
    entry.record.heartbeat_at = ts;
    entry.record.last_checked_at = ts;
    entry.record.current_activity = params.activity;
    entry.record.progress = { ...params.progress };
    entry.record.products_examined = params.counters.products_examined;
    entry.record.prices_detected = params.counters.prices_detected;
    entry.record.price_changes = params.counters.price_changes;
    entry.record.prices_unchanged = params.counters.prices_unchanged;
    entry.record.rejected_count = params.counters.rejected_count;
    entry.record.verification_writes = params.counters.verification_writes;
    entry.record.pages_visited = params.counters.pages_visited;
    entry.record.elapsed_seconds = Number(
      Math.max(0, (Date.parse(ts) - Date.parse(entry.record.started_at)) / 1000).toFixed(1)
    );
    if (params.event === 'job_completed') {
      entry.terminal = true;
      entry.record.finished_at = ts;
      entry.record.duration_seconds = entry.record.elapsed_seconds;
    }
    saveRuntimeJournal();
  }

  busEmitter.emit(`job:${jobId}`, payload);
  return payload;
}

async function pgSafeQuery(client: PoolClient | Pool, sql: string, params: unknown[] = []) {
  return client.query(sql, params);
}

async function createJobInPg(pool: Pool, source: ScrapingSourceId, startedAt: string): Promise<number | null> {
  try {
    const res = await pgSafeQuery(
      pool,
      `INSERT INTO scraping_jobs (source, status, started_at, products_collected, owner_pid, heartbeat_at, products_examined, prices_detected, price_changes, prices_unchanged, rejected_count, verification_writes, pages_visited)
       VALUES ($1, 'running', $2, 0, $3, $2, 0, 0, 0, 0, 0, 0, 0)
       RETURNING id`,
      [source, startedAt, process.pid]
    );
    return Number(res.rows[0]?.id) || null;
  } catch {
    return null;
  }
}

async function syncJobCountersToPg(
  pool: Pool,
  jobId: number,
  counters: ScrapingCounters,
  extra: { status?: string; finishedAt?: string | null; errors?: string | null; productsCollected?: number }
): Promise<boolean> {
  try {
    const nowIso = new Date().toISOString();
    await pgSafeQuery(
      pool,
      `UPDATE scraping_jobs
       SET status = COALESCE($2, status),
           finished_at = COALESCE($3, finished_at),
           errors = COALESCE($4, errors),
           products_collected = COALESCE($5, products_collected),
           heartbeat_at = $6,
           last_checked_at = $6,
           products_examined = $7,
           prices_detected = $8,
           price_changes = $9,
           prices_unchanged = $10,
           rejected_count = $11,
           verification_writes = $12,
           pages_visited = $13
       WHERE id = $1`,
      [
        jobId,
        extra.status ?? null,
        extra.finishedAt ?? null,
        extra.errors ?? null,
        extra.productsCollected ?? null,
        nowIso,
        counters.products_examined,
        counters.prices_detected,
        counters.price_changes,
        counters.prices_unchanged,
        counters.rejected_count,
        counters.verification_writes,
        counters.pages_visited,
      ]
    );
    return true;
  } catch {
    return false;
  }
}

async function persistCandidateToPg(
  pool: Pool,
  source: ScrapingSourceId,
  jobId: number,
  item: ScrapedCandidate,
  sourceStatus: string
): Promise<{
  productId: number;
  priceChanged: boolean;
  previousPrice: number | null;
  comparisonResult: string | null;
}> {
  const client = await pool.connect();
  try {
    await client.query('BEGIN');
    const prodRes = await client.query(
      `SELECT id FROM products WHERE model_ref = $1 LIMIT 1`,
      [item.model_ref]
    );
    let productId: number;
    if (prodRes.rows.length > 0) {
      productId = Number(prodRes.rows[0].id);
      await client.query(
        `UPDATE products SET source_url = COALESCE($2, source_url), image_url = COALESCE($3, image_url) WHERE id = $1`,
        [productId, item.source_url, item.image_url]
      );
    } else {
      const ins = await client.query(
        `INSERT INTO products (name, brand, model_ref, category, description, image_url, source, source_url, created_at)
         VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
         RETURNING id`,
        [
          item.name,
          item.brand,
          item.model_ref,
          normalizeCategory(item.category),
          item.description,
          item.image_url,
          source,
          item.source_url,
          item.collected_at,
        ]
      );
      productId = Number(ins.rows[0].id);
    }

    const sellerRes = await client.query(
      `SELECT id FROM sellers WHERE name = $1 AND platform = $2 LIMIT 1`,
      [item.seller_name, item.platform]
    );
    let sellerId: number;
    if (sellerRes.rows.length > 0) {
      sellerId = Number(sellerRes.rows[0].id);
    } else {
      const insSel = await client.query(
        `INSERT INTO sellers (name, platform, website_url) VALUES ($1, $2, $3) RETURNING id`,
        [item.seller_name, item.platform, item.website_url]
      );
      sellerId = Number(insSel.rows[0].id);
    }

    const lastPriceRes = await client.query(
      `SELECT price, collected_at FROM prices
       WHERE product_id = $1 AND seller_id = $2 AND verification_status = 'verified'
       ORDER BY collected_at DESC, id DESC LIMIT 1`,
      [productId, sellerId]
    );
    const hadPrevious = lastPriceRes.rows.length > 0;
    const previousPrice = hadPrevious ? Number(lastPriceRes.rows[0].price) : null;
    const isChanged =
      !hadPrevious || Number((previousPrice ?? 0).toFixed(2)) !== Number(item.price.toFixed(2));
    const collectedAtIso = toIsoUtcTimestamp(item.collected_at);
    let observedAt = collectedAtIso;

    if (isChanged) {
      await client.query(
        `INSERT INTO prices (product_id, seller_id, price, currency, availability, source, source_url, verification_status, collected_at)
         VALUES ($1, $2, $3, $4, $5, $6, $7, 'verified', $8)`,
        [
          productId,
          sellerId,
          item.price,
          item.currency,
          item.availability,
          source,
          item.source_url,
          collectedAtIso,
        ]
      );
    } else {
      observedAt = toIsoUtcTimestamp(lastPriceRes.rows[0].collected_at, collectedAtIso);
    }

    let comparisonResult: string | null = null;
    const voCheck = await client.query(
      `SELECT 1 FROM information_schema.tables WHERE table_schema = current_schema() AND table_name = 'verification_observations'`
    );
    if (voCheck.rows.length > 0) {
      comparisonResult = classifyComparison({
        price: item.price,
        previousPrice,
        availability: item.availability,
        sourceStatus,
      });
      await client.query(
        `INSERT INTO verification_observations
         (product_id, seller_id, source, source_url, checked_at, observed_at, price, previous_price, currency, verification_status, comparison_result, job_id)
         VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, 'verified', $10, $11)`,
        [
          productId,
          sellerId,
          source,
          item.source_url,
          collectedAtIso,
          observedAt,
          item.price,
          previousPrice,
          item.currency,
          comparisonResult,
          jobId,
        ]
      );
    }

    await client.query('COMMIT');
    return {
      productId,
      priceChanged: hadPrevious && isChanged,
      previousPrice,
      comparisonResult,
    };
  } catch (err) {
    await client.query('ROLLBACK').catch(() => {});
    throw err;
  } finally {
    client.release();
  }
}

function persistCandidateInMemory(
  source: ScrapingSourceId,
  item: ScrapedCandidate
): { productId: number; priceChanged: boolean; previousPrice: number | null } {
  let prod = dataStore.products.find((p) => p.model_ref === item.model_ref);
  if (!prod) {
    const nextProdId = dataStore.products.reduce((m, p) => Math.max(m, p.id), 0) + 1;
    prod = {
      id: nextProdId,
      name: item.name,
      brand: item.brand,
      model_ref: item.model_ref,
      category: normalizeCategory(item.category),
      description: item.description,
      image_url: item.image_url,
      source,
      source_url: sanitizePublicUrl(item.source_url),
      created_at: item.collected_at,
      url_is_valid: true,
      is_duplicate_name: false,
    };
    dataStore.products.push(prod);
  }

  let seller = dataStore.sellers.find(
    (s) => s.name === item.seller_name && s.platform === item.platform
  );
  if (!seller) {
    const nextSelId = dataStore.sellers.reduce((m, s) => Math.max(m, s.id), 0) + 1;
    seller = {
      id: nextSelId,
      name: item.seller_name,
      platform: item.platform,
      website_url: item.website_url,
    };
    dataStore.sellers.push(seller);
  }

  const prevPrices = dataStore.prices
    .filter(
      (ph) =>
        ph.product_id === prod!.id &&
        ph.seller_id === seller!.id &&
        ph.verification_status === 'verified'
    )
    .sort((a, b) => b.collected_at.localeCompare(a.collected_at) || b.id - a.id);

  const hadPrev = prevPrices.length > 0;
  const previousPrice = hadPrev ? prevPrices[0].price : null;
  const isChanged =
    !hadPrev || Number((previousPrice ?? 0).toFixed(2)) !== Number(item.price.toFixed(2));

  if (isChanged) {
    const nextPriceId = dataStore.prices.reduce((m, p) => Math.max(m, p.id), 0) + 1;
    dataStore.prices.push({
      id: nextPriceId,
      product_id: prod.id,
      seller_id: seller.id,
      seller_name: seller.name,
      platform: seller.platform,
      price: item.price,
      currency: item.currency,
      availability: item.availability,
      source,
      source_url: sanitizePublicUrl(item.source_url),
      verification_status: 'verified',
      collected_at: item.collected_at,
      market_scope: item.currency === 'MAD' ? 'morocco_mad' : 'open_gbp',
    });
  }
  dataStore.revisionCounter++;

  return {
    productId: prod.id,
    priceChanged: hadPrev && isChanged,
    previousPrice,
  };
}

async function executeJob(
  jobId: number,
  source: ScrapingSourceId,
  targetUrl: string | undefined,
  maxPages: number,
  pool: Pool | null
): Promise<LiveJobRecord> {
  const counters = defaultCounters();
  const entry = runtimeJobs.get(jobId)!;
  const errors: string[] = [];

  try {
    emitJobEvent(jobId, {
      event: 'job_started',
      source,
      status: 'running',
      monitorStatus: 'RUNNING',
      activity: `Initialisation du collecteur ${source}`,
      counters,
      progress: makeProgress(0, null, false),
      data: { max_pages: maxPages, database_backend: pool ? 'postgresql' : 'memory_runtime' },
    });

    if (source === 'amazon') {
      const policyMsg =
        "Collecte Amazon suspendue par conformité (ToS & robots.txt) : l'automatisation HTML directe sans identifiants API officiels (PA-API 5.0) est bloquée.";
      errors.push(policyMsg);
      emitJobEvent(jobId, {
        event: 'warning',
        source,
        status: 'running',
        monitorStatus: 'BLOCKED',
        activity: policyMsg,
        counters,
        progress: makeProgress(0, null, false),
        data: { policy: 'PA-API_REQUIRED' },
      });

      if (pool) {
        await syncJobCountersToPg(pool, jobId, counters, {
          status: 'blocked_policy',
          finishedAt: new Date().toISOString(),
          errors: policyMsg,
          productsCollected: 0,
        });
      }
      entry.record.errors = policyMsg;
      emitJobEvent(jobId, {
        event: 'job_completed',
        source,
        status: 'blocked_policy',
        monitorStatus: 'BLOCKED',
        activity: policyMsg,
        counters,
        progress: makeProgress(0, null, false),
        data: { errors },
      });
      return entry.record;
    }

    const domains = ALLOWED_DOMAINS[source];
    const startUrl = targetUrl?.trim() || DEFAULT_URLS[source];
    validateTargetUrl(startUrl, domains);

    const robots = await checkRobotsAllowed(startUrl, domains);

    // Per RFC 9309: 404 on robots.txt means no restrictions (allowed)
    // Fail closed on network errors
    if (!robots.allowed) {
      // Map RobotsCheckStatus to monitor status
      const rawStatusMap: Record<RobotsCheckStatus, string> = {
        ROBOTS_DISALLOWED: 'blocked_policy',
        HTTP_403: 'blocked_policy',
        HTTP_429: 'rate_limited',
        HTTP_503: 'source_unavailable',
        NETWORK_ERROR: 'source_unavailable',
        SSL_ERROR: 'source_unavailable',
        ROBOTS_UNREACHABLE: 'source_unavailable', // 404 → fail closed per original behavior, but note: RFC 9309 says allow
        SOURCE_UNAVAILABLE: 'source_unavailable',
      };
      const rawStatus = rawStatusMap[robots.status] ?? 'source_unavailable';
      const monStatus = mapMonitorStatus(rawStatus, true);
      const msg = `Collecte ${source} ${getRobotsMsg(robots.status)} pour ${startUrl}.`;
      errors.push(msg);
      emitJobEvent(jobId, {
        event: 'error',
        source,
        status: 'running',
        monitorStatus: monStatus,
        activity: msg,
        counters,
        progress: makeProgress(0, null, false),
        data: { url: startUrl, http_status: robots.rawHttpStatus, robots_status: robots.status },
      });
      if (pool) {
        await syncJobCountersToPg(pool, jobId, counters, {
          status: rawStatus,
          finishedAt: new Date().toISOString(),
          errors: msg,
          productsCollected: 0,
        });
      }
      entry.record.errors = msg;
      emitJobEvent(jobId, {
        event: 'job_completed',
        source,
        status: rawStatus,
        monitorStatus: monStatus,
        activity: msg,
        counters,
        progress: makeProgress(0, null, false),
        data: { errors, robots_status: robots.status },
      });
      return entry.record;
    }

    // robots.allowed === true: proceed (especially when 404 = no robots.txt per RFC 9309)
    // No need to emit error; just continue to the scraping loop
    // The msg variable is not needed here since we're proceeding
    const _unusedMsg = ``;

    let currentUrl: string | null = startUrl;
    const collected: ScrapedCandidate[] = [];
    let rawScrapeStatus = 'completed';
    const delayMs = minDelayOverrideMs ?? 350;

    for (let pageIdx = 0; pageIdx < maxPages; pageIdx++) {
      if (!currentUrl) break;
      if (pageIdx > 0 && delayMs > 0) {
        await new Promise((r) => setTimeout(r, delayMs));
      }

      try {
        const resp = await performHttpGet(currentUrl, domains, 12_000);
        if (resp.status === 429) {
          const msg = `Limitation HTTP 429 détectée sur ${source} (${currentUrl}).`;
          errors.push(msg);
          rawScrapeStatus = collected.length > 0 ? 'partial_success' : 'rate_limited';
          emitJobEvent(jobId, {
            event: 'error',
            source,
            status: 'running',
            monitorStatus: mapMonitorStatus(rawScrapeStatus),
            activity: msg,
            counters,
            progress: makeProgress(0, null, false),
            data: { url: currentUrl, http_status: 429 },
          });
          break;
        }
        if (resp.status === 401 || resp.status === 403) {
          const msg = `Accès bloqué par la source (HTTP ${resp.status}) sur ${currentUrl}.`;
          errors.push(msg);
          rawScrapeStatus = collected.length > 0 ? 'partial_success' : 'blocked_policy';
          emitJobEvent(jobId, {
            event: 'error',
            source,
            status: 'running',
            monitorStatus: mapMonitorStatus(rawScrapeStatus),
            activity: msg,
            counters,
            progress: makeProgress(0, null, false),
            data: { url: currentUrl, http_status: resp.status },
          });
          break;
        }
        if (resp.status >= 400) {
          const msg = `Erreur HTTP ${resp.status} sur ${currentUrl}.`;
          errors.push(msg);
          rawScrapeStatus = collected.length > 0 ? 'partial_success' : 'source_unavailable';
          emitJobEvent(jobId, {
            event: 'error',
            source,
            status: 'running',
            monitorStatus: mapMonitorStatus(rawScrapeStatus),
            activity: msg,
            counters,
            progress: makeProgress(0, null, false),
            data: { url: currentUrl, http_status: resp.status },
          });
          break;
        }

        const html = await resp.text();
        if (containsBotChallenge(html)) {
          const msg = `Challenge anti-bot / CAPTCHA détecté sur ${source}. Collecte interrompue.`;
          errors.push(msg);
          rawScrapeStatus = collected.length > 0 ? 'partial_success' : 'blocked_policy';
          emitJobEvent(jobId, {
            event: 'error',
            source,
            status: 'running',
            monitorStatus: mapMonitorStatus(rawScrapeStatus),
            activity: msg,
            counters,
            progress: makeProgress(0, null, false),
            data: { url: currentUrl, http_status: resp.status },
          });
          break;
        }

        const parsed: { items: ScrapedCandidate[]; rejectedCount: number; nextUrl: string | null } =
          parseJumiaHtml(html, currentUrl);

        counters.pages_visited += 1;
        counters.rejected_count += parsed.rejectedCount;
        collected.push(...parsed.items);

        if (pool) {
          await syncJobCountersToPg(pool, jobId, counters, {});
        }

        emitJobEvent(jobId, {
          event: 'page_visited',
          source,
          status: 'running',
          monitorStatus: 'RUNNING',
          activity: `Page ${counters.pages_visited} visitée (${parsed.items.length} produit(s) extrait(s))`,
          counters,
          progress: makeProgress(0, null, false),
          data: {
            url: currentUrl,
            page_number: counters.pages_visited,
            items_found: parsed.items.length,
            rejected_on_page: parsed.rejectedCount,
            http_status: resp.status,
          },
        });

        currentUrl = parsed.nextUrl;
      } catch (fetchErr) {
        const msg =
          fetchErr instanceof Error ? fetchErr.message : `Erreur réseau sur ${currentUrl}`;
        errors.push(msg);
        rawScrapeStatus = collected.length > 0 ? 'partial_success' : 'source_unavailable';
        emitJobEvent(jobId, {
          event: 'error',
          source,
          status: 'running',
          monitorStatus: mapMonitorStatus(rawScrapeStatus),
          activity: msg,
          counters,
          progress: makeProgress(0, null, false),
          data: { url: currentUrl },
        });
        break;
      }
    }

    if (counters.rejected_count > 0) {
      emitJobEvent(jobId, {
        event: 'warning',
        source,
        status: 'running',
        monitorStatus: 'RUNNING',
        activity: `${counters.rejected_count} fiche(s) rejetée(s) lors du parsing/validation.`,
        counters,
        progress: makeProgress(0, collected.length || null, collected.length > 0),
      });
    }

    let dbPersistenceConfirmed = false;
    if (!pool) {
      const warnMsg =
        'DATABASE_URL non configurée : écritures appliquées en mémoire runtime locale uniquement (non persistées dans Neon PostgreSQL).';
      errors.push(warnMsg);
      emitJobEvent(jobId, {
        event: 'warning',
        source,
        status: 'running',
        monitorStatus: 'RUNNING',
        activity: warnMsg,
        counters,
        progress: makeProgress(0, collected.length || null, collected.length > 0),
      });
    }

    const totalItems = collected.length;
    let persistedCount = 0;

    for (let idx = 0; idx < totalItems; idx++) {
      const item = collected[idx];
      const progress = makeProgress(idx + 1, totalItems, totalItems > 0);
      counters.products_examined += 1;

      emitJobEvent(jobId, {
        event: 'product_examined',
        source,
        status: 'running',
        monitorStatus: 'RUNNING',
        activity: `Analyse : ${item.name} (${idx + 1}/${totalItems})`,
        counters,
        progress,
        data: { product_name: item.name, model_ref: item.model_ref, source_url: item.source_url },
      });

      let productId = 0;
      let priceChanged = false;
      let previousPrice: number | null = null;
      let comparisonResult: string | null = null;

      if (pool) {
        const res = await persistCandidateToPg(pool, source, jobId, item, rawScrapeStatus);
        productId = res.productId;
        priceChanged = res.priceChanged;
        previousPrice = res.previousPrice;
        comparisonResult = res.comparisonResult;
        // Also mirror into live dataStore cache
        persistCandidateInMemory(source, item);
      } else {
        const res = persistCandidateInMemory(source, item);
        productId = res.productId;
        priceChanged = res.priceChanged;
        previousPrice = res.previousPrice;
      }

      counters.prices_detected += 1;
      emitJobEvent(jobId, {
        event: 'price_detected',
        source,
        status: 'running',
        monitorStatus: 'RUNNING',
        activity: `Produit : ${item.name} — Prix : ${item.price.toFixed(2)} ${item.currency}`,
        counters,
        progress,
        data: {
          product_name: item.name,
          product_id: productId,
          model_ref: item.model_ref,
          price: item.price,
          currency: item.currency,
          availability: item.availability,
        },
      });

      if (priceChanged) {
        counters.price_changes += 1;
        emitJobEvent(jobId, {
          event: 'price_changed',
          source,
          status: 'running',
          monitorStatus: 'RUNNING',
          activity: `Variation de prix pour ${item.model_ref} : ${previousPrice?.toFixed(2)} → ${item.price.toFixed(2)} ${item.currency}`,
          counters,
          progress,
          data: {
            product_id: productId,
            model_ref: item.model_ref,
            previous_price: previousPrice,
            new_price: item.price,
            currency: item.currency,
          },
        });
      } else if (previousPrice !== null) {
        counters.prices_unchanged += 1;
      }

      if (pool && comparisonResult !== null) {
        counters.verification_writes += 1;
        emitJobEvent(jobId, {
          event: 'observation_persisted',
          source,
          status: 'running',
          monitorStatus: 'RUNNING',
          activity: `Observation persistée en PostgreSQL pour ${item.model_ref} (${comparisonResult})`,
          counters,
          progress,
          data: {
            product_id: productId,
            model_ref: item.model_ref,
            comparison_result: comparisonResult,
            verification_writes: counters.verification_writes,
          },
        });
      }

      persistedCount += 1;
      if (pool && ((idx + 1) % 5 === 0 || idx + 1 === totalItems)) {
        await syncJobCountersToPg(pool, jobId, counters, { productsCollected: persistedCount });
      }
    }

    if (pool) {
      const pgUpdated = await syncJobCountersToPg(pool, jobId, counters, {
        productsCollected: persistedCount,
      });
      dbPersistenceConfirmed =
        pgUpdated && (persistedCount === 0 || counters.verification_writes >= persistedCount);
      if (persistedCount > 0 && counters.verification_writes < persistedCount) {
        errors.push(
          `Écritures de vérification incomplètes (${counters.verification_writes}/${persistedCount}).`
        );
      }
    }

    let finalStatus: string;
    if (
      rawScrapeStatus === 'completed' &&
      errors.length === 0 &&
      dbPersistenceConfirmed &&
      persistedCount > 0
    ) {
      finalStatus = 'completed';
    } else if (rawScrapeStatus === 'completed' || rawScrapeStatus === 'partial_success') {
      finalStatus = 'partial_success';
    } else {
      finalStatus = rawScrapeStatus;
    }

    const finalMonitorStatus = mapMonitorStatus(finalStatus, true);
    const finishedIso = new Date().toISOString();
    const errText = errors.length > 0 ? errors.join('\n') : null;
    entry.record.products_collected = persistedCount;
    entry.record.errors = errText;

    if (pool) {
      await syncJobCountersToPg(pool, jobId, counters, {
        status: finalStatus,
        finishedAt: finishedIso,
        errors: errText,
        productsCollected: persistedCount,
      });
    }

    if (finalStatus === 'completed' || finalStatus === 'partial_success') {
      try {
        exportScrapedResultsToJson({
          jobId,
          source,
          status: finalStatus,
          products: collected,
          errors,
          scrapedAt: finishedIso,
        });
      } catch (err) {
        console.warn(`[ScrapingService] Failed to export JSON for job ${jobId}:`, err);
      }
    }

    const finalProgress =
      totalItems > 0
        ? makeProgress(totalItems, totalItems, true)
        : makeProgress(counters.pages_visited, null, false);

    emitJobEvent(jobId, {
      event: 'job_completed',
      source,
      status: finalStatus,
      monitorStatus: finalMonitorStatus,
      activity: `Collecte terminée (${finalMonitorStatus}) · ${counters.products_examined} examiné(s), ${counters.verification_writes} écriture(s) PostgreSQL`,
      counters,
      progress: finalProgress,
      data: {
        products_collected: persistedCount,
        db_writes_confirmed: dbPersistenceConfirmed,
        errors,
      },
      timestamp: finishedIso,
    });
    return entry.record;
  } catch (err) {
    const errMsg = err instanceof Error ? err.message : 'Erreur interne du collecteur';
    const finishedIso = new Date().toISOString();
    entry.record.errors = errMsg;
    if (pool) {
      await syncJobCountersToPg(pool, jobId, counters, {
        status: 'failed',
        finishedAt: finishedIso,
        errors: errMsg,
        productsCollected: entry.record.products_collected,
      });
    }
    emitJobEvent(jobId, {
      event: 'error',
      source,
      status: 'failed',
      monitorStatus: 'FAILED',
      activity: errMsg,
      counters,
      progress: makeProgress(0, null, false),
      timestamp: finishedIso,
    });
    emitJobEvent(jobId, {
      event: 'job_completed',
      source,
      status: 'failed',
      monitorStatus: 'FAILED',
      activity: `Collecte en échec : ${errMsg}`,
      counters,
      progress: makeProgress(0, null, false),
      data: { errors: [errMsg] },
      timestamp: finishedIso,
    });
    return entry.record;
  } finally {
    activeSourceLocks.delete(source);
  }
}

export async function startScrapingJob(params: {
  source: string;
  targetUrl?: string;
  maxPages?: number;
  asyncMode?: boolean;
}): Promise<LiveJobRecord> {
  const source = params.source.trim() as ScrapingSourceId;
  if (!VALID_SOURCES.has(source)) {
    throw new InvalidSourceError(`Source inconnue : ${params.source}`);
  }
  const existingLockId = activeSourceLocks.get(source);
  if (existingLockId !== undefined) {
    throw new DuplicateActiveJobError(
      `Une collecte est déjà active pour '${source}' (job #${existingLockId}).`,
      existingLockId
    );
  }

  const pool = getPgPool();
  if (pool) {
    try {
      const runningRes = await pgSafeQuery(
        pool,
        `SELECT id, started_at, heartbeat_at FROM scraping_jobs WHERE source = $1 AND status = 'running' ORDER BY id DESC LIMIT 1`,
        [source]
      );
      if (runningRes.rows.length > 0) {
        const row = runningRes.rows[0];
        const dbJobId = Number(row.id);
        const lastActivity = row.heartbeat_at || row.started_at;
        const ageSec = lastActivity
          ? Math.max(0, (Date.now() - Date.parse(String(lastActivity))) / 1000)
          : Infinity;
        const isLocallyTracked = runtimeJobs.has(dbJobId) && !runtimeJobs.get(dbJobId)?.terminal;

        // If job is not tracked in this active server process AND has had no heartbeat for > 45s:
        if (!isLocallyTracked && ageSec > 45) {
          await pgSafeQuery(
            pool,
            `UPDATE scraping_jobs
             SET status = 'interrupted',
                 finished_at = NOW(),
                 errors = COALESCE(errors, 'Collecte interrompue suite au redémarrage du serveur ou expiration du délai.')
             WHERE id = $1 AND status = 'running'`,
            [dbJobId]
          );
        } else {
          throw new DuplicateActiveJobError(
            `Une collecte est déjà active en base pour '${source}' (job #${dbJobId}).`,
            dbJobId
          );
        }
      }
    } catch (err) {
      if (err instanceof DuplicateActiveJobError) throw err;
    }
  }

  const maxPages = Math.max(1, Math.min(5, Number(params.maxPages) || 1));
  const startedIso = new Date().toISOString();
  const pgId = pool ? await createJobInPg(pool, source, startedIso) : null;
  const maxStoreId = dataStore.scrapingJobs.reduce((m, j) => Math.max(m, j.id), 0);
  const maxRuntimeId = Array.from(runtimeJobs.keys()).reduce((m, id) => Math.max(m, id), 0);
  const jobId = pgId ?? Math.max(maxStoreId, maxRuntimeId) + 1;

  activeSourceLocks.set(source, jobId);

  const initialRecord: LiveJobRecord = {
    id: jobId,
    source,
    status: 'running',
    monitor_status: 'RUNNING',
    started_at: startedIso,
    finished_at: null,
    duration_seconds: null,
    elapsed_seconds: 0,
    heartbeat_at: startedIso,
    last_checked_at: startedIso,
    products_collected: 0,
    products_examined: 0,
    prices_detected: 0,
    price_changes: 0,
    prices_unchanged: 0,
    rejected_count: 0,
    verification_writes: 0,
    pages_visited: 0,
    error_count: 0,
    errors: null,
    current_activity: `Job #${jobId} créé pour ${source}`,
    progress: makeProgress(0, null, false),
  };

  runtimeJobs.set(jobId, {
    record: initialRecord,
    events: [],
    lastSeq: 0,
    terminal: false,
  });
  dataStore.scrapingJobs.unshift(initialRecord);
  dataStore.revisionCounter++;

  emitJobEvent(jobId, {
    event: 'job_created',
    source,
    status: 'running',
    monitorStatus: 'RUNNING',
    activity: `Job #${jobId} créé pour la source ${source}`,
    counters: defaultCounters(),
    progress: makeProgress(0, null, false),
    data: { started_at: startedIso },
    timestamp: startedIso,
  });

  if (params.asyncMode) {
    setImmediate(() => {
      executeJob(jobId, source, params.targetUrl, maxPages, pool).catch(() => {});
    });
    return { ...initialRecord };
  }

  return executeJob(jobId, source, params.targetUrl, maxPages, pool);
}

function rowToLiveJob(row: Record<string, unknown>): LiveJobRecord {
  const startedAt = toIsoUtcTimestamp(row.started_at);
  const finishedAt = row.finished_at ? toIsoUtcTimestamp(row.finished_at) : null;
  const heartbeatAt = row.heartbeat_at ? toIsoUtcTimestamp(row.heartbeat_at) : null;
  const lastCheckedAt = row.last_checked_at ? toIsoUtcTimestamp(row.last_checked_at) : finishedAt;
  const endMs = finishedAt ? Date.parse(finishedAt) : Date.now();
  const elapsed = Number(Math.max(0, (endMs - Date.parse(startedAt)) / 1000).toFixed(1));
  const status = String(row.status || 'completed');
  const source = String(row.source || '');

  return {
    id: Number(row.id),
    source,
    status,
    monitor_status: mapMonitorStatus(status, source !== 'amazon'),
    started_at: startedAt,
    finished_at: finishedAt,
    duration_seconds: finishedAt ? elapsed : null,
    elapsed_seconds: elapsed,
    heartbeat_at: heartbeatAt,
    last_checked_at: lastCheckedAt,
    products_collected: Number(row.products_collected || 0),
    products_examined:
      row.products_examined != null ? Number(row.products_examined) : Number(row.products_collected || 0),
    prices_detected: row.prices_detected != null ? Number(row.prices_detected) : 0,
    price_changes: row.price_changes != null ? Number(row.price_changes) : 0,
    prices_unchanged: row.prices_unchanged != null ? Number(row.prices_unchanged) : 0,
    rejected_count: row.rejected_count != null ? Number(row.rejected_count) : 0,
    verification_writes: row.verification_writes != null ? Number(row.verification_writes) : 0,
    pages_visited: row.pages_visited != null ? Number(row.pages_visited) : 0,
    error_count: row.errors ? 1 : 0,
    errors: row.errors ? String(row.errors) : null,
    current_activity: null,
    progress: makeProgress(0, null, false),
  };
}

export async function listActiveScrapingJobs(): Promise<LiveJobRecord[]> {
  const memActive = Array.from(runtimeJobs.values())
    .filter((e) => e.record.status === 'running')
    .map((e) => ({
      ...e.record,
      elapsed_seconds: Number(
        Math.max(0, (Date.now() - Date.parse(e.record.started_at)) / 1000).toFixed(1)
      ),
    }));

  const pool = getPgPool();
  if (!pool) return memActive;

  try {
    const res = await pgSafeQuery(
      pool,
      `SELECT * FROM scraping_jobs WHERE status = 'running' ORDER BY started_at DESC, id DESC`
    );
    const byId = new Map<number, LiveJobRecord>();
    for (const r of res.rows) {
      const rec = rowToLiveJob(r);
      byId.set(rec.id, rec);
    }
    for (const m of memActive) {
      byId.set(m.id, m);
    }
    return Array.from(byId.values()).sort((a, b) => b.id - a.id);
  } catch {
    return memActive;
  }
}

export async function listAllScrapingJobs(limit = 25): Promise<LiveJobRecord[]> {
  const pool = getPgPool();
  if (pool) {
    try {
      const res = await pgSafeQuery(
        pool,
        `SELECT * FROM scraping_jobs ORDER BY started_at DESC, id DESC LIMIT $1`,
        [limit]
      );
      return res.rows.map((r) => {
        const rec = rowToLiveJob(r);
        const live = runtimeJobs.get(rec.id);
        return live ? { ...live.record } : rec;
      });
    } catch {
      // fallback to memory store
    }
  }

  return dataStore.scrapingJobs.slice(0, limit).map((j) => {
    const live = runtimeJobs.get(j.id);
    if (live) {
      return {
        ...live.record,
        elapsed_seconds:
          live.record.status === 'running'
            ? Number(Math.max(0, (Date.now() - Date.parse(live.record.started_at)) / 1000).toFixed(1))
            : live.record.elapsed_seconds,
      };
    }
    const dur =
      j.finished_at && j.started_at
        ? Number(((Date.parse(j.finished_at) - Date.parse(j.started_at)) / 1000).toFixed(1))
        : null;
    return {
      ...j,
      monitor_status: mapMonitorStatus(j.status, j.source !== 'amazon'),
      duration_seconds: dur,
      elapsed_seconds: dur,
      heartbeat_at: j.finished_at,
      last_checked_at: j.finished_at,
      verification_writes: 0,
      pages_visited: 0,
      current_activity: null,
      progress: makeProgress(0, null, false),
    };
  });
}

export async function getScrapingJobDetail(
  jobId: number,
  afterSeq = 0
): Promise<LiveJobDetail | null> {
  const live = runtimeJobs.get(jobId);
  if (live) {
    const elapsed =
      live.record.status === 'running'
        ? Number(Math.max(0, (Date.now() - Date.parse(live.record.started_at)) / 1000).toFixed(1))
        : live.record.elapsed_seconds;
    return {
      ...live.record,
      elapsed_seconds: elapsed,
      last_seq: live.lastSeq,
      events: live.events.filter((ev) => ev.seq > afterSeq),
    };
  }

  const pool = getPgPool();
  if (pool) {
    try {
      const res = await pgSafeQuery(pool, `SELECT * FROM scraping_jobs WHERE id = $1`, [jobId]);
      if (res.rows.length > 0) {
        const base = rowToLiveJob(res.rows[0]);
        return { ...base, last_seq: 0, events: [] };
      }
    } catch {
      // ignore and fallback
    }
  }

  const hist = dataStore.scrapingJobs.find((j) => j.id === jobId);
  if (!hist) return null;
  const dur =
    hist.finished_at && hist.started_at
      ? Number(((Date.parse(hist.finished_at) - Date.parse(hist.started_at)) / 1000).toFixed(1))
      : null;
  return {
    ...hist,
    monitor_status: mapMonitorStatus(hist.status, hist.source !== 'amazon'),
    duration_seconds: dur,
    elapsed_seconds: dur,
    heartbeat_at: hist.finished_at,
    last_checked_at: hist.finished_at,
    verification_writes: 0,
    pages_visited: 0,
    current_activity: null,
    progress: makeProgress(0, null, false),
    last_seq: 0,
    events: [],
  };
}

export function getActiveJobForSource(source: string): LiveJobRecord | null {
  const activeId = activeSourceLocks.get(source);
  if (activeId !== undefined) {
    const entry = runtimeJobs.get(activeId);
    if (entry) return { ...entry.record };
  }
  for (const entry of runtimeJobs.values()) {
    if (entry.record.source === source && entry.record.status === 'running') {
      return { ...entry.record };
    }
  }
  return null;
}

export function subscribeJobEvents(
  jobId: number,
  afterSeq: number,
  onEvent: (ev: ScrapingEventPayload) => void,
  onDone: () => void
): { replay: ScrapingEventPayload[]; terminal: boolean; unsubscribe: () => void } {
  const entry = runtimeJobs.get(jobId);
  const replay = entry ? entry.events.filter((ev) => ev.seq > afterSeq) : [];
  const terminal = entry ? entry.terminal : false;

  if (terminal) {
    return {
      replay,
      terminal: true,
      unsubscribe: () => {},
    };
  }

  const channel = `job:${jobId}`;
  const listener = (ev: ScrapingEventPayload) => {
    if (ev.seq <= afterSeq) return;
    onEvent(ev);
    if (ev.event === 'job_completed') {
      busEmitter.off(channel, listener);
      onDone();
    }
  };
  busEmitter.on(channel, listener);

  return {
    replay,
    terminal: false,
    unsubscribe: () => {
      busEmitter.off(channel, listener);
    },
  };
}

export async function getDatabaseHealthStatus(): Promise<{
  connected: boolean;
  dialect: string;
  database: string;
  server_version: string;
  provider: string;
}> {
  const pool = getPgPool();
  if (pool) {
    try {
      const res = await pool.query(`SELECT current_database() AS db, version() AS ver`);
      const row = res.rows[0] || {};
      const isNeon = (process.env.DATABASE_URL || '').includes('neon.tech');
      return {
        connected: true,
        dialect: 'postgresql',
        database: String(row.db || 'neondb'),
        server_version: String(row.ver || 'PostgreSQL'),
        provider: isNeon ? 'neon' : 'postgresql',
      };
    } catch (err) {
      console.error('[database] Pool health check query error:', err);
    }
  }
  return {
    connected: true,
    dialect: 'memory',
    database: 'memory_runtime',
    server_version: 'Node.js Runtime Dataset Engine',
    provider: 'runtime-memory',
  };
}

export function exportScrapedResultsToJson(params: {
  jobId: number | string;
  source: string;
  status: string;
  products: any[];
  errors?: string[];
  scrapedAt?: string;
  outputDir?: string;
}): string {
  const dir = params.outputDir || path.resolve(process.cwd(), 'data', 'scraped');
  if (!fs.existsSync(dir)) {
    fs.mkdirSync(dir, { recursive: true });
  }

  const scrapedDate = params.scrapedAt ? new Date(params.scrapedAt) : new Date();
  const dateStr = scrapedDate.toISOString().slice(0, 10);
  const rawJob = String(params.jobId).trim();
  const jobToken = /^\d+$/.test(rawJob) ? `job${rawJob}` : rawJob;
  const siteStr = String(params.source).trim().toLowerCase().replace(/\s+/g, '_');
  const baseFilename = `${siteStr}_${dateStr}_${jobToken}.json`;

  let filePath = path.join(dir, baseFilename);
  if (fs.existsSync(filePath)) {
    let counter = 1;
    const stem = `${siteStr}_${dateStr}_${jobToken}`;
    while (fs.existsSync(filePath)) {
      filePath = path.join(dir, `${stem}_${counter}.json`);
      counter++;
    }
  }

  const serializedProducts = (params.products || []).map((p) => {
    let priceVal: number | null = null;
    if (typeof p.price === 'number') {
      priceVal = p.price;
    } else if (p.price != null && !Number.isNaN(Number(p.price))) {
      priceVal = Number(p.price);
    }

    const extractedStr = toIsoUtcTimestamp(p.collected_at ?? p.extracted_at);

    return {
      name: String(p.name || '').trim(),
      price: priceVal,
      currency: String(p.currency || 'MAD').trim(),
      url: String(p.source_url || p.url || p.website_url || '').trim(),
      image: p.image_url || p.image || null,
      availability: String(p.availability || 'unverified').trim(),
      extracted_at: extractedStr,
    };
  });

  const payload = {
    site: siteStr,
    source: siteStr,
    scraped_at: toIsoUtcTimestamp(params.scrapedAt),
    date: dateStr,
    status: params.status,
    products_count: serializedProducts.length,
    products: serializedProducts,
    errors: params.errors || [],
  };

  fs.writeFileSync(filePath, JSON.stringify(payload, null, 2), 'utf-8');
  return filePath;
}

function normalizeAvailabilityValue(raw: unknown): ScrapedCandidate['availability'] {
  const txt = String(raw ?? '').trim().toLowerCase();
  if (!txt) return 'unverified';
  if (
    txt.includes('out of stock') ||
    txt.includes('rupture') ||
    txt.includes('épuisé') ||
    txt.includes('indisponible') ||
    txt.includes('currently unavailable')
  ) {
    return 'out_of_stock';
  }
  if (txt.includes('low stock') || txt.includes('only ') || txt.includes('bientôt épuisé')) {
    return 'low_stock';
  }
  if (txt.includes('in stock') || txt.includes('en stock') || txt.includes('disponible')) {
    return 'in_stock';
  }
  return 'unverified';
}

function detectCurrencyFromRaw(rawPrice: string | null | undefined, explicitCurrency: unknown): string {
  const exp = String(explicitCurrency ?? '').trim().toUpperCase();
  if (exp === 'EUR' || exp === 'USD' || exp === 'MAD' || exp === 'GBP') return exp;
  const p = String(rawPrice ?? '');
  if (p.includes('€') || /\beur\b/i.test(p)) return 'EUR';
  if (p.includes('$') || /\busd\b/i.test(p)) return 'USD';
  if (p.includes('£') || /\bgbp\b/i.test(p)) return 'GBP';
  if (/\b(mad|dh|dhs)\b/i.test(p)) return 'MAD';
  return 'EUR';
}

function deriveAmazonModelRef(rawAsinOrId: unknown, title: string, sourceUrl: string): string {
  const raw = String(rawAsinOrId ?? '').trim();
  if (raw) {
    return raw.toUpperCase().startsWith('ASIN-') ? raw.toUpperCase() : `ASIN-${raw.toUpperCase()}`;
  }
  const dpMatch = sourceUrl.match(/\/(?:dp|gp\/product)\/([A-Z0-9]{8,12})/i);
  if (dpMatch) return `ASIN-${dpMatch[1].toUpperCase()}`;
  const slug = title.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 12);
  return slug ? `ASIN-${slug}` : `ASIN-IMP-${Date.now()}`;
}

function sanitizeAmazonUrl(rawUrl: unknown, fallbackWebsite: string): string {
  const raw = String(rawUrl ?? '').trim();
  if (!raw) return fallbackWebsite;
  try {
    const u = new URL(raw, fallbackWebsite);
    if (u.protocol === 'http:' || u.protocol === 'https:') {
      return u.toString();
    }
  } catch {
    // ignore invalid URL
  }
  return fallbackWebsite;
}

export function parseAmazonHtml(
  html: string,
  baseUrl = 'https://www.amazon.fr'
): { items: ScrapedCandidate[]; rejectedCount: number } {
  const $ = cheerio.load(html);
  const items: ScrapedCandidate[] = [];
  const seen = new Set<string>();
  let rejectedCount = 0;

  $('[data-asin]').each((_i, el) => {
    const card = $(el);
    const asin = (card.attr('data-asin') || '').trim();
    if (!asin) return;

    const titleEl = card.find('h2, .a-text-normal').first();
    const priceEl = card.find('.a-price .a-offscreen, .a-price-whole').first();
    const brandEl = card.find('.a-row .a-size-base-plus, .brand-name').first();
    const linkEl = card.find('a[href]').first();
    const imgEl = card.find('img').first();

    const title = titleEl.text().replace(/\s+/g, ' ').trim();
    const rawPriceText = priceEl.text().trim();
    const price = parsePrice(rawPriceText);

    if (!title || price === null) {
      rejectedCount++;
      return;
    }

    const rawHref = (linkEl.attr('href') || '').trim();
    const sourceUrl = sanitizeAmazonUrl(rawHref || `/dp/${asin}`, baseUrl);
    const modelRef = deriveAmazonModelRef(asin, title, sourceUrl);
    const dedupKey = `${modelRef}|amazon`;
    if (seen.has(dedupKey)) return;
    seen.add(dedupKey);

    const imgRaw = imgEl.attr('src') || null;
    const imageUrl =
      imgRaw && /^https?:\/\//i.test(imgRaw.trim()) ? imgRaw.trim() : null;

    items.push({
      name: title,
      brand: brandEl.text().replace(/\s+/g, ' ').trim() || 'Non spécifiée',
      model_ref: modelRef,
      category: 'Non spécifiée',
      price,
      currency: detectCurrencyFromRaw(rawPriceText, undefined),
      seller_name: 'Amazon EU Sarl',
      platform: 'Amazon',
      website_url: baseUrl,
      source_url: sourceUrl,
      availability: normalizeAvailabilityValue(card.text()),
      description: null,
      image_url: imageUrl,
      collected_at: new Date().toISOString(),
    });
  });

  // Fallback: single Amazon product detail page (/dp/ASIN)
  if (items.length === 0) {
    const title = $('#productTitle').first().text().replace(/\s+/g, ' ').trim();
    const rawPriceText = $(
      '#corePriceDisplay_desktop_feature_div .a-price .a-offscreen, #corePrice_feature_div .a-price .a-offscreen, #priceblock_ourprice, #priceblock_dealprice, #tp_price_block_total_price_ww .a-offscreen, .apexPriceToPay .a-offscreen'
    )
      .first()
      .text()
      .trim();
    const price = parsePrice(rawPriceText);

    const canonicalRaw = (
      $('link[rel="canonical"]').attr('href') ||
      $('meta[property="og:url"]').attr('content') ||
      ''
    ).trim();
    const asinFromInput = (
      $('input#ASIN').attr('value') ||
      $('input[name="ASIN"]').attr('value') ||
      $('[data-asin]').filter((_i, el) => Boolean($(el).attr('data-asin')?.trim())).first().attr('data-asin') ||
      ''
    ).trim();
    const asinMatch = canonicalRaw.match(/\/(?:dp|gp\/product)\/([A-Z0-9]{10})/i);
    const asin = asinFromInput || (asinMatch ? asinMatch[1].toUpperCase() : '');

    if (title && price !== null) {
      const effectiveBaseUrl = /amazon\.com/i.test(canonicalRaw)
        ? 'https://www.amazon.com'
        : /amazon\.fr/i.test(canonicalRaw)
          ? 'https://www.amazon.fr'
          : baseUrl;
      const sourceUrl = sanitizeAmazonUrl(
        canonicalRaw || (asin ? `/dp/${asin}` : effectiveBaseUrl),
        effectiveBaseUrl
      );
      const modelRef = deriveAmazonModelRef(asin || undefined, title, sourceUrl);
      const rawBrand = $('#bylineInfo, #brand').first().text().replace(/\s+/g, ' ').trim();
      const brand = rawBrand
        .replace(/^(?:Marque\s*:\s*|Brand\s*:\s*|Visiter la boutique\s*|Visit the\s*)/i, '')
        .replace(/\s*Store$/i, '')
        .trim();
      const imgRaw =
        $('#landingImage').attr('data-old-hires') ||
        $('#landingImage').attr('src') ||
        $('#imgBlkFront').attr('src') ||
        $('meta[property="og:image"]').attr('content') ||
        null;
      const imageUrl =
        imgRaw && /^https?:\/\//i.test(imgRaw.trim()) ? imgRaw.trim() : null;
      const availabilityText = $('#availability').first().text().replace(/\s+/g, ' ').trim();
      const bullets = $('#feature-bullets ul li span.a-list-item')
        .map((_i, el) => $(el).text().replace(/\s+/g, ' ').trim())
        .get()
        .filter((t) => t.length > 0 && t.length < 300)
        .slice(0, 5);

      items.push({
        name: title,
        brand: brand || 'Non spécifiée',
        model_ref: modelRef,
        category: 'Non spécifiée',
        price,
        currency: detectCurrencyFromRaw(
          rawPriceText,
          effectiveBaseUrl.includes('amazon.com') ? 'USD' : 'EUR'
        ),
        seller_name: effectiveBaseUrl.includes('amazon.com') ? 'Amazon US' : 'Amazon EU Sarl',
        platform: 'Amazon',
        website_url: effectiveBaseUrl,
        source_url: sourceUrl,
        availability: normalizeAvailabilityValue(availabilityText),
        description: bullets.length > 0 ? bullets.join(' • ') : null,
        image_url: imageUrl,
        collected_at: new Date().toISOString(),
      });
    } else if (title || rawPriceText) {
      rejectedCount++;
    }
  }

  return { items, rejectedCount };
}

function normalizeAmazonRecordObject(
  rec: Record<string, unknown>,
  baseUrl: string
): ScrapedCandidate | null {
  const title = String(rec.title ?? rec.name ?? '').replace(/\s+/g, ' ').trim();
  const rawPrice = rec.current_price ?? rec.price;
  const price =
    typeof rawPrice === 'number'
      ? Number.isFinite(rawPrice) && rawPrice > 0
        ? Number(rawPrice.toFixed(2))
        : null
      : parsePrice(typeof rawPrice === 'string' ? rawPrice : null);

  if (!title || price === null) return null;

  const sourceUrl = sanitizeAmazonUrl(rec.product_url ?? rec.url ?? rec.source_url, baseUrl);
  const modelRef = deriveAmazonModelRef(rec.asin ?? rec.product_id ?? rec.model_ref, title, sourceUrl);
  const brandRaw = String(rec.brand ?? '').trim();
  const catRaw = String(rec.category ?? '').trim();
  const sellerRaw = String(rec.seller ?? rec.seller_name ?? '').trim();
  const descRaw = rec.description != null ? String(rec.description).trim() : '';
  const imgRaw = rec.image_url ?? rec.image;
  const imageUrl =
    typeof imgRaw === 'string' && /^https?:\/\//i.test(imgRaw.trim()) ? imgRaw.trim() : null;
  const currency = detectCurrencyFromRaw(
    typeof rawPrice === 'string' ? rawPrice : null,
    rec.currency
  );
  const websiteUrl =
    sourceUrl.includes('amazon.com')
      ? 'https://www.amazon.com'
      : baseUrl;

  return {
    name: title,
    brand: brandRaw || 'Non spécifiée',
    model_ref: modelRef,
    category: catRaw ? normalizeCategory(catRaw) : 'Non spécifiée',
    price,
    currency,
    seller_name: sellerRaw || (websiteUrl.includes('amazon.com') ? 'Amazon US' : 'Amazon EU Sarl'),
    platform: 'Amazon',
    website_url: websiteUrl,
    source_url: sourceUrl,
    availability: normalizeAvailabilityValue(rec.availability),
    description: descRaw || null,
    image_url: imageUrl,
    collected_at: toIsoUtcTimestamp(rec.scraped_at ?? rec.collected_at ?? rec.extracted_at),
  };
}

export function parseAmazonJson(
  content: string,
  baseUrl = 'https://www.amazon.fr'
): { items: ScrapedCandidate[]; rejectedCount: number } {
  const parsed = JSON.parse(content) as unknown;
  let records: unknown[] = [];
  if (Array.isArray(parsed)) {
    records = parsed;
  } else if (parsed && typeof parsed === 'object') {
    const obj = parsed as Record<string, unknown>;
    if (Array.isArray(obj.products)) records = obj.products;
    else if (Array.isArray(obj.items)) records = obj.items;
    else records = [obj];
  }

  const items: ScrapedCandidate[] = [];
  const seen = new Set<string>();
  let rejectedCount = 0;

  for (const r of records) {
    if (!r || typeof r !== 'object') {
      rejectedCount++;
      continue;
    }
    const candidate = normalizeAmazonRecordObject(r as Record<string, unknown>, baseUrl);
    if (!candidate) {
      rejectedCount++;
      continue;
    }
    if (seen.has(candidate.model_ref)) continue;
    seen.add(candidate.model_ref);
    items.push(candidate);
  }

  return { items, rejectedCount };
}

function splitCsvLine(line: string, delimiter: string): string[] {
  const result: string[] = [];
  let current = '';
  let inQuotes = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') {
      if (inQuotes && line[i + 1] === '"') {
        current += '"';
        i++;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (ch === delimiter && !inQuotes) {
      result.push(current.trim());
      current = '';
    } else {
      current += ch;
    }
  }
  result.push(current.trim());
  return result;
}

export function parseAmazonCsv(
  content: string,
  baseUrl = 'https://www.amazon.fr'
): { items: ScrapedCandidate[]; rejectedCount: number } {
  const lines = content
    .replace(/^\uFEFF/, '')
    .split(/\r?\n/)
    .filter((l) => l.trim().length > 0);
  if (lines.length < 2) {
    return { items: [], rejectedCount: lines.length === 1 ? 0 : 0 };
  }
  const delimiter = lines[0].includes(';') && !lines[0].includes(',') ? ';' : ',';
  const headers = splitCsvLine(lines[0], delimiter).map((h) => h.toLowerCase());

  const items: ScrapedCandidate[] = [];
  const seen = new Set<string>();
  let rejectedCount = 0;

  for (let idx = 1; idx < lines.length; idx++) {
    const cols = splitCsvLine(lines[idx], delimiter);
    const rec: Record<string, unknown> = {};
    for (let c = 0; c < headers.length; c++) {
      if (headers[c]) rec[headers[c]] = cols[c] ?? '';
    }
    const candidate = normalizeAmazonRecordObject(rec, baseUrl);
    if (!candidate) {
      rejectedCount++;
      continue;
    }
    if (seen.has(candidate.model_ref)) continue;
    seen.add(candidate.model_ref);
    items.push(candidate);
  }

  return { items, rejectedCount };
}

export async function importAmazonLocalJob(params: {
  content: string;
  format?: 'auto' | 'html' | 'json' | 'csv';
  filename?: string;
  websiteUrl?: string;
}): Promise<LiveJobRecord> {
  const rawContent = String(params.content ?? '').trim();
  if (!rawContent) {
    throw new InvalidSourceError('Contenu du fichier vide.');
  }

  const lowerName = (params.filename || '').trim().toLowerCase();
  let fmt = params.format && params.format !== 'auto' ? params.format : 'auto';
  if (fmt === 'auto') {
    if (lowerName.endsWith('.json') || rawContent.startsWith('{') || rawContent.startsWith('[')) {
      fmt = 'json';
    } else if (lowerName.endsWith('.csv')) {
      fmt = 'csv';
    } else if (lowerName.endsWith('.html') || lowerName.endsWith('.htm') || rawContent.includes('<')) {
      fmt = 'html';
    } else {
      fmt = 'csv';
    }
  }

  const baseUrl =
    params.websiteUrl && /^https?:\/\/(www\.)?amazon\.(fr|com)/i.test(params.websiteUrl.trim())
      ? params.websiteUrl.trim()
      : 'https://www.amazon.fr';

  let parsed: { items: ScrapedCandidate[]; rejectedCount: number };
  try {
    if (fmt === 'json') parsed = parseAmazonJson(rawContent, baseUrl);
    else if (fmt === 'csv') parsed = parseAmazonCsv(rawContent, baseUrl);
    else parsed = parseAmazonHtml(rawContent, baseUrl);
  } catch (err) {
    throw new InvalidSourceError(
      `Impossible de lire le fichier ${fmt.toUpperCase()} : ${err instanceof Error ? err.message : 'format invalide'}`
    );
  }

  const source: ScrapingSourceId = 'amazon';
  const pool = getPgPool();
  const startedIso = new Date().toISOString();
  const pgId = pool ? await createJobInPg(pool, source, startedIso) : null;
  const maxStoreId = dataStore.scrapingJobs.reduce((m, j) => Math.max(m, j.id), 0);
  const maxRuntimeId = Array.from(runtimeJobs.keys()).reduce((m, id) => Math.max(m, id), 0);
  const jobId = pgId ?? Math.max(maxStoreId, maxRuntimeId) + 1;

  const counters = defaultCounters();
  counters.rejected_count = parsed.rejectedCount;
  counters.pages_visited = 1;
  const errors: string[] = [];

  const initialRecord: LiveJobRecord = {
    id: jobId,
    source,
    status: 'running',
    monitor_status: 'RUNNING',
    started_at: startedIso,
    finished_at: null,
    duration_seconds: null,
    elapsed_seconds: 0,
    heartbeat_at: startedIso,
    last_checked_at: startedIso,
    products_collected: 0,
    products_examined: 0,
    prices_detected: 0,
    price_changes: 0,
    prices_unchanged: 0,
    rejected_count: parsed.rejectedCount,
    verification_writes: 0,
    pages_visited: 1,
    error_count: 0,
    errors: null,
    current_activity: `Import local conforme Amazon (${fmt.toUpperCase()})`,
    progress: makeProgress(0, parsed.items.length || null, parsed.items.length > 0),
  };

  const entry: RuntimeJobEntry = {
    record: initialRecord,
    events: [],
    lastSeq: 0,
    terminal: false,
  };
  runtimeJobs.set(jobId, entry);
  dataStore.scrapingJobs.unshift(initialRecord);
  dataStore.revisionCounter++;

  emitJobEvent(jobId, {
    event: 'job_created',
    source,
    status: 'running',
    monitorStatus: 'RUNNING',
    activity: `Job #${jobId} créé (import local conforme Amazon · ${fmt.toUpperCase()})`,
    counters,
    progress: makeProgress(0, parsed.items.length || null, parsed.items.length > 0),
    data: { mode: 'local_compliant_import', format: fmt, filename: params.filename || null },
    timestamp: startedIso,
  });

  if (parsed.rejectedCount > 0) {
    emitJobEvent(jobId, {
      event: 'warning',
      source,
      status: 'running',
      monitorStatus: 'RUNNING',
      activity: `${parsed.rejectedCount} ligne(s)/carte(s) Amazon rejetée(s) (titre ou prix invalide).`,
      counters,
      progress: makeProgress(0, parsed.items.length || null, parsed.items.length > 0),
    });
  }

  if (parsed.items.length === 0) {
    const emptyMsg =
      fmt === 'html'
        ? 'Aucun produit Amazon valide détecté dans le fichier HTML. Utilisez une page de résultats (/s?k=...) ou une fiche produit (/dp/ASIN), pas la page d’accueil.'
        : `Aucun produit Amazon valide détecté dans le fichier ${fmt.toUpperCase()}.`;
    errors.push(emptyMsg);
    const finishedIso = new Date().toISOString();
    entry.record.errors = emptyMsg;
    if (pool) {
      await syncJobCountersToPg(pool, jobId, counters, {
        status: 'failed',
        finishedAt: finishedIso,
        errors: emptyMsg,
        productsCollected: 0,
      });
    }
    emitJobEvent(jobId, {
      event: 'job_completed',
      source,
      status: 'failed',
      monitorStatus: 'FAILED',
      activity: emptyMsg,
      counters,
      progress: makeProgress(0, 0, false),
      data: { errors },
      timestamp: finishedIso,
    });
    return { ...entry.record };
  }

  let dbPersistenceConfirmed = false;
  if (!pool) {
    const warnMsg =
      'DATABASE_URL non configurée : import appliqué en mémoire runtime locale uniquement (non persisté dans Neon PostgreSQL).';
    errors.push(warnMsg);
    emitJobEvent(jobId, {
      event: 'warning',
      source,
      status: 'running',
      monitorStatus: 'RUNNING',
      activity: warnMsg,
      counters,
      progress: makeProgress(0, parsed.items.length, true),
    });
  }

  let persistedCount = 0;
  for (let idx = 0; idx < parsed.items.length; idx++) {
    const item = parsed.items[idx];
    const progress = makeProgress(idx + 1, parsed.items.length, true);
    counters.products_examined += 1;

    emitJobEvent(jobId, {
      event: 'product_examined',
      source,
      status: 'running',
      monitorStatus: 'RUNNING',
      activity: `Import Amazon : ${item.name.slice(0, 70)} (${idx + 1}/${parsed.items.length})`,
      counters,
      progress,
      data: { model_ref: item.model_ref, source_url: item.source_url },
    });

    let productId = 0;
    let priceChanged = false;
    let previousPrice: number | null = null;
    let comparisonResult: string | null = null;

    if (pool) {
      const res = await persistCandidateToPg(pool, source, jobId, item, 'completed');
      productId = res.productId;
      priceChanged = res.priceChanged;
      previousPrice = res.previousPrice;
      comparisonResult = res.comparisonResult;
      persistCandidateInMemory(source, item);
    } else {
      const res = persistCandidateInMemory(source, item);
      productId = res.productId;
      priceChanged = res.priceChanged;
      previousPrice = res.previousPrice;
    }

    counters.prices_detected += 1;
    emitJobEvent(jobId, {
      event: 'price_detected',
      source,
      status: 'running',
      monitorStatus: 'RUNNING',
      activity: `Prix détecté (${item.model_ref}) : ${item.price.toFixed(2)} ${item.currency}`,
      counters,
      progress,
      data: {
        product_id: productId,
        model_ref: item.model_ref,
        price: item.price,
        currency: item.currency,
        availability: item.availability,
      },
    });

    if (priceChanged) {
      counters.price_changes += 1;
      emitJobEvent(jobId, {
        event: 'price_changed',
        source,
        status: 'running',
        monitorStatus: 'RUNNING',
        activity: `Variation de prix pour ${item.model_ref} : ${previousPrice?.toFixed(2)} → ${item.price.toFixed(2)} ${item.currency}`,
        counters,
        progress,
        data: {
          product_id: productId,
          model_ref: item.model_ref,
          previous_price: previousPrice,
          new_price: item.price,
          currency: item.currency,
        },
      });
    } else if (previousPrice !== null) {
      counters.prices_unchanged += 1;
    }

    if (pool && comparisonResult !== null) {
      counters.verification_writes += 1;
      emitJobEvent(jobId, {
        event: 'observation_persisted',
        source,
        status: 'running',
        monitorStatus: 'RUNNING',
        activity: `Observation Amazon persistée en PostgreSQL (${item.model_ref})`,
        counters,
        progress,
        data: {
          product_id: productId,
          model_ref: item.model_ref,
          comparison_result: comparisonResult,
          verification_writes: counters.verification_writes,
        },
      });
    }

    persistedCount += 1;
  }

  if (pool) {
    const pgUpdated = await syncJobCountersToPg(pool, jobId, counters, {
      productsCollected: persistedCount,
    });
    dbPersistenceConfirmed =
      pgUpdated && (persistedCount === 0 || counters.verification_writes >= persistedCount);
  }

  const finalStatus =
    dbPersistenceConfirmed && errors.length === 0 && parsed.rejectedCount === 0
      ? 'completed'
      : 'partial_success';
  const finalMonitorStatus = mapMonitorStatus(finalStatus, true);
  const finishedIso = new Date().toISOString();
  const errText = errors.length > 0 ? errors.join('\n') : null;
  entry.record.products_collected = persistedCount;
  entry.record.errors = errText;

  if (pool) {
    await syncJobCountersToPg(pool, jobId, counters, {
      status: finalStatus,
      finishedAt: finishedIso,
      errors: errText,
      productsCollected: persistedCount,
    });
  }

  try {
    exportScrapedResultsToJson({
      jobId,
      source,
      status: finalStatus,
      products: parsed.items,
      errors,
      scrapedAt: finishedIso,
    });
  } catch (err) {
    console.warn(`[ScrapingService] Failed to export Amazon import JSON for job ${jobId}:`, err);
  }

  emitJobEvent(jobId, {
    event: 'job_completed',
    source,
    status: finalStatus,
    monitorStatus: finalMonitorStatus,
    activity: `Import local Amazon terminé (${finalMonitorStatus}) · ${persistedCount} produit(s) importé(s), ${counters.verification_writes} écriture(s) PostgreSQL`,
    counters,
    progress: makeProgress(persistedCount, persistedCount, true),
    data: {
      products_collected: persistedCount,
      db_writes_confirmed: dbPersistenceConfirmed,
      mode: 'local_compliant_import',
      format: fmt,
      errors,
    },
    timestamp: finishedIso,
  });

  return { ...entry.record };
}
