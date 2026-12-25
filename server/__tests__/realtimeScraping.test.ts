import http from 'node:http';
import express from 'express';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import type { Pool } from 'pg';
import { apiRouter } from '../apiRouter';
import {
  resetRuntimeScrapingForTests,
  setScraperTestHooks,
  type FetchResponseLike,
} from '../realtimeScraping';

const TEST_API_KEY = 'vitest-scraper-key-999';

function createTestServer(): Promise<{ server: http.Server; baseUrl: string }> {
  const app = express();
  app.use('/api/v1', apiRouter);
  return new Promise((resolve) => {
    const server = app.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      const port = typeof addr === 'object' && addr ? addr.port : 0;
      resolve({ server, baseUrl: `http://127.0.0.1:${port}/api/v1` });
    });
  });
}

function makeResponse(status: number, body: string, headers: Record<string, string> = {}): FetchResponseLike {
  return {
    status,
    headers: {
      get: (name: string) => headers[name.toLowerCase()] ?? null,
    },
    text: async () => body,
  };
}

function parseSseFrames(raw: string): Array<{ id: number; event: string; data: Record<string, unknown> }> {
  const frames: Array<{ id: number; event: string; data: Record<string, unknown> }> = [];
  for (const chunk of raw.split('\n\n')) {
    const trimmed = chunk.trim();
    if (!trimmed || trimmed.startsWith(':')) continue;
    let id = 0;
    let event = 'message';
    let data: Record<string, unknown> | null = null;
    for (const line of trimmed.split('\n')) {
      if (line.startsWith('id:')) id = Number(line.slice(3).trim());
      else if (line.startsWith('event:')) event = line.slice(6).trim();
      else if (line.startsWith('data:')) data = JSON.parse(line.slice(5).trim()) as Record<string, unknown>;
    }
    if (data) frames.push({ id, event, data });
  }
  return frames;
}

const SAMPLE_JUMIA_HTML = `
<html><body>
  <article class="prd" data-id="JUM101">
    <a class="core" href="/alpha-smart-watch-101.html" data-gtm-id="JUM101" data-gtm-brand="Alpha" data-gtm-category="Électronique">
      <h3 class="name">Alpha Smart Watch</h3>
      <div class="prc">29.50 Dhs</div>
    </a>
  </article>
  <article class="prd" data-id="JUM102">
    <a class="core" href="/beta-invalid-price-102.html" data-gtm-id="JUM102">
      <h3 class="name">Beta Invalid Price Item</h3>
      <div class="prc">Free</div>
    </a>
  </article>
</body></html>
`;

describe('Node/Express Real-Time Scraping Monitor & SSE', () => {
  let server: http.Server | null = null;
  let baseUrl = '';
  const prevApiKey = process.env.SCRAPER_API_KEY;
  const prevDbUrl = process.env.DATABASE_URL;

  beforeEach(async () => {
    resetRuntimeScrapingForTests();
    process.env.SCRAPER_API_KEY = TEST_API_KEY;
    delete process.env.DATABASE_URL;
    setScraperTestHooks({ minDelayMs: 0 });
    const srv = await createTestServer();
    server = srv.server;
    baseUrl = srv.baseUrl;
  });

  afterEach(async () => {
    resetRuntimeScrapingForTests();
    if (prevApiKey === undefined) delete process.env.SCRAPER_API_KEY;
    else process.env.SCRAPER_API_KEY = prevApiKey;
    if (prevDbUrl === undefined) delete process.env.DATABASE_URL;
    else process.env.DATABASE_URL = prevDbUrl;

    if (server) {
      await new Promise<void>((resolve) => server!.close(() => resolve()));
      server = null;
    }
  });

  it('reports missing server configuration separately from an invalid API key', async () => {
    delete process.env.SCRAPER_API_KEY;
    const missingConfigRes = await fetch(`${baseUrl}/scraping/jobs/start`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ source: 'jumia', max_pages: 1 }),
    });
    expect(missingConfigRes.status).toBe(503);
    expect(await missingConfigRes.json()).toMatchObject({
      detail: expect.stringContaining('SCRAPER_API_KEY'),
    });

    process.env.SCRAPER_API_KEY = TEST_API_KEY;
    const invalidKeyRes = await fetch(`${baseUrl}/scraping/jobs/start`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: 'Bearer invalid-test-key',
      },
      body: JSON.stringify({ source: 'jumia', max_pages: 1 }),
    });
    expect(invalidKeyRes.status).toBe(401);
  });

  it('streams all real scraping events over SSE and reports PARTIAL_SUCCESS when Postgres DB is not configured', async () => {
    setScraperTestHooks({
      minDelayMs: 0,
      fetcher: async (url: string) => {
        if (url.endsWith('/robots.txt')) {
          return makeResponse(200, 'User-agent: *\nAllow: /\n');
        }
        return makeResponse(200, SAMPLE_JUMIA_HTML);
      },
    });

    const startRes = await fetch(`${baseUrl}/scraping/jobs/start`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${TEST_API_KEY}`,
      },
      body: JSON.stringify({ source: 'jumia', max_pages: 1 }),
    });
    expect(startRes.status).toBe(202);
    const started = (await startRes.json()) as { id: number; status: string };
    expect(started.status).toBe('running');

    const sseRes = await fetch(`${baseUrl}/scraping/jobs/${started.id}/events`);
    expect(sseRes.status).toBe(200);
    expect(sseRes.headers.get('content-type')).toContain('text/event-stream');
    const sseText = await sseRes.text();
    const frames = parseSseFrames(sseText);

    const eventNames = frames.map((f) => f.event);
    expect(eventNames).toContain('job_created');
    expect(eventNames).toContain('job_started');
    expect(eventNames).toContain('page_visited');
    expect(eventNames).toContain('product_examined');
    expect(eventNames).toContain('price_detected');
    expect(eventNames).toContain('warning'); // 1 rejected item ('Free') + non-PG runtime warning
    expect(eventNames).toContain('job_completed');

    const finalFrame = frames[frames.length - 1];
    expect(finalFrame.data.status).toBe('partial_success');
    expect(finalFrame.data.monitor_status).toBe('PARTIAL_SUCCESS');
    const counters = finalFrame.data.counters as Record<string, number>;
    expect(counters.products_examined).toBe(1);
    expect(counters.prices_detected).toBe(1);
    expect(counters.rejected_count).toBe(1);
    expect(counters.pages_visited).toBe(1);
  });

  it('returns SUCCESS only when PostgreSQL persistence writes are confirmed and emits price_changed & observation_persisted', async () => {
    const executedQueries: string[] = [];
    process.env.DATABASE_URL = 'postgresql://fake-neon-host/neondb';

    const fakeClient = {
      query: async (sql: string) => {
        executedQueries.push(sql);
        if (sql.includes('INSERT INTO scraping_jobs')) {
          return { rows: [{ id: 8801 }] };
        }
        if (sql.includes('SELECT id FROM products')) return { rows: [{ id: 501 }] };
        if (sql.includes('SELECT id FROM sellers')) return { rows: [{ id: 601 }] };
        if (sql.includes('FROM prices')) {
          return { rows: [{ price: 35.0, collected_at: '2026-12-01T00:00:00.000Z' }] };
        }
        if (sql.includes('information_schema.tables')) {
          return { rows: [{ '?column?': 1 }] };
        }
        return { rows: [] };
      },
      release: () => {},
    };

    const fakePool = {
      query: async (sql: string) => {
        executedQueries.push(sql);
        if (sql.includes('INSERT INTO scraping_jobs')) return { rows: [{ id: 8801 }] };
        if (sql.includes('SELECT id FROM scraping_jobs WHERE source')) return { rows: [] };
        return { rows: [] };
      },
      connect: async () => fakeClient,
      end: async () => {},
    } as unknown as Pool;

    setScraperTestHooks({
      minDelayMs: 0,
      poolFactory: () => fakePool,
      fetcher: async (url: string) => {
        if (url.endsWith('/robots.txt')) return makeResponse(200, 'User-agent: *\nAllow: /\n');
        return makeResponse(200, SAMPLE_JUMIA_HTML);
      },
    });

    const res = await fetch(`${baseUrl}/scraping/jobs`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${TEST_API_KEY}`,
      },
      body: JSON.stringify({ source: 'jumia', max_pages: 1, async_mode: false }),
    });

    expect(res.status).toBe(201);
    const job = (await res.json()) as {
      id: number;
      status: string;
      monitor_status: string;
      verification_writes: number;
      price_changes: number;
    };
    expect(job.id).toBe(8801);
    expect(job.status).toBe('completed');
    expect(job.monitor_status).toBe('SUCCESS');
    expect(job.verification_writes).toBe(1);
    expect(job.price_changes).toBe(1);
    expect(executedQueries.some((q) => q.includes('INSERT INTO verification_observations'))).toBe(true);

    const detailRes = await fetch(`${baseUrl}/scraping/jobs/${job.id}`);
    const detail = (await detailRes.json()) as { events: Array<{ event: string }> };
    const evNames = detail.events.map((e) => e.event);
    expect(evNames).toContain('price_changed');
    expect(evNames).toContain('observation_persisted');
    expect(evNames).toContain('job_completed');
  });

  it('prevents duplicate active jobs (409), keeps Amazon BLOCKED, and supports SSE reconnection replay', async () => {
    let releasePage!: () => void;
    const pageGate = new Promise<void>((resolve) => {
      releasePage = resolve;
    });

    setScraperTestHooks({
      minDelayMs: 0,
      fetcher: async (url: string) => {
        if (url.endsWith('/robots.txt')) return makeResponse(200, 'User-agent: *\nAllow: /\n');
        await pageGate;
        return makeResponse(200, SAMPLE_JUMIA_HTML);
      },
    });

    const firstRes = await fetch(`${baseUrl}/scraping/jobs/start`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${TEST_API_KEY}`,
      },
      body: JSON.stringify({ source: 'jumia', max_pages: 1 }),
    });
    expect(firstRes.status).toBe(202);
    const firstJob = (await firstRes.json()) as { id: number };

    // Duplicate run for the same source must be rejected with 409 Conflict
    const dupRes = await fetch(`${baseUrl}/scraping/jobs/start`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${TEST_API_KEY}`,
      },
      body: JSON.stringify({ source: 'jumia', max_pages: 1 }),
    });
    expect(dupRes.status).toBe(409);
    const dupBody = (await dupRes.json()) as { active_job_id: number };
    expect(dupBody.active_job_id).toBe(firstJob.id);

    releasePage();

    // Wait for completion via SSE
    const sseFull = await fetch(`${baseUrl}/scraping/jobs/${firstJob.id}/events`);
    const fullFrames = parseSseFrames(await sseFull.text());
    expect(fullFrames.length).toBeGreaterThan(3);

    // Reconnection replay using Last-Event-ID skips earlier sequences
    const pivotSeq = fullFrames[2].id;
    const replayRes = await fetch(`${baseUrl}/scraping/jobs/${firstJob.id}/events`, {
      headers: { 'Last-Event-ID': String(pivotSeq) },
    });
    const replayFrames = parseSseFrames(await replayRes.text());
    expect(replayFrames.length).toBeGreaterThan(0);
    expect(replayFrames.every((f) => f.id > pivotSeq)).toBe(true);

    // Amazon remains BLOCKED
    const amazonRes = await fetch(`${baseUrl}/scraping/jobs`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${TEST_API_KEY}`,
      },
      body: JSON.stringify({ source: 'amazon', max_pages: 1 }),
    });
    expect(amazonRes.status).toBe(201);
    const amazonJob = (await amazonRes.json()) as { status: string; monitor_status: string };
    expect(amazonJob.status).toBe('blocked_policy');
    expect(amazonJob.monitor_status).toBe('BLOCKED');
  });

  it('emits error event and finishes with FAILED on HTTP 503 source error', async () => {
    setScraperTestHooks({
      minDelayMs: 0,
      fetcher: async (url: string) => {
        if (url.endsWith('/robots.txt')) return makeResponse(200, 'User-agent: *\nAllow: /\n');
        return makeResponse(503, 'Service Unavailable');
      },
    });

    const res = await fetch(`${baseUrl}/scraping/jobs`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${TEST_API_KEY}`,
      },
      body: JSON.stringify({ source: 'jumia', max_pages: 1 }),
    });
    expect(res.status).toBe(201);
    const job = (await res.json()) as { id: number; status: string; monitor_status: string };
    expect(job.status).toBe('source_unavailable');
    expect(job.monitor_status).toBe('FAILED');

    const detailRes = await fetch(`${baseUrl}/scraping/jobs/${job.id}`);
    const detail = (await detailRes.json()) as { events: Array<{ event: string }> };
    expect(detail.events.some((e) => e.event === 'error')).toBe(true);
    expect(detail.events[detail.events.length - 1].event).toBe('job_completed');
  });

  it('rejects missing/invalid API keys with 401 and unconfigured server keys with 503', async () => {
    const unauthorizedRes = await fetch(`${baseUrl}/scraping/jobs/start`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: 'Bearer wrong-key',
      },
      body: JSON.stringify({ source: 'jumia', max_pages: 1 }),
    });
    expect(unauthorizedRes.status).toBe(401);

    delete process.env.SCRAPER_API_KEY;
    const unconfiguredRes = await fetch(`${baseUrl}/scraping/jobs/start`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${TEST_API_KEY}`,
      },
      body: JSON.stringify({ source: 'jumia', max_pages: 1 }),
    });
    expect(unconfiguredRes.status).toBe(503);
  });

  it('serializes PostgreSQL Date objects returned by pg into ISO-8601 UTC instead of Date.prototype.toString()', async () => {
    const verificationInsertParams: unknown[][] = [];
    process.env.DATABASE_URL = 'postgresql://fake-neon-host/neondb';

    const pgDateObj = new Date('2026-12-13T17:02:25.117Z');
    const fakeClient = {
      query: async (sql: string, params: unknown[] = []) => {
        if (sql.includes('INSERT INTO scraping_jobs')) return { rows: [{ id: 8802 }] };
        if (sql.includes('SELECT id FROM products')) return { rows: [{ id: 501 }] };
        if (sql.includes('SELECT id FROM sellers')) return { rows: [{ id: 601 }] };
        if (sql.includes('FROM prices')) {
          // Same price (29.50) + real JS Date object as returned by node-postgres for timestamptz
          return { rows: [{ price: 29.5, collected_at: pgDateObj }] };
        }
        if (sql.includes('information_schema.tables')) {
          return { rows: [{ '?column?': 1 }] };
        }
        if (sql.includes('INSERT INTO verification_observations')) {
          verificationInsertParams.push(params);
        }
        return { rows: [] };
      },
      release: () => {},
    };

    const fakePool = {
      query: async (sql: string) => {
        if (sql.includes('INSERT INTO scraping_jobs')) return { rows: [{ id: 8802 }] };
        if (sql.includes('SELECT id FROM scraping_jobs WHERE source')) return { rows: [] };
        return { rows: [] };
      },
      connect: async () => fakeClient,
      end: async () => {},
    } as unknown as Pool;

    setScraperTestHooks({
      minDelayMs: 0,
      poolFactory: () => fakePool,
      fetcher: async (url: string) => {
        if (url.endsWith('/robots.txt')) return makeResponse(200, 'User-agent: *\nAllow: /\n');
        return makeResponse(200, SAMPLE_JUMIA_HTML);
      },
    });

    const res = await fetch(`${baseUrl}/scraping/jobs`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${TEST_API_KEY}`,
      },
      body: JSON.stringify({ source: 'jumia', max_pages: 1, async_mode: false }),
    });

    expect(res.status).toBe(201);
    const job = (await res.json()) as { status: string; verification_writes: number; prices_unchanged: number };
    expect(job.status).toBe('completed');
    expect(job.prices_unchanged).toBe(1);
    expect(job.verification_writes).toBe(1);
    expect(verificationInsertParams.length).toBe(1);
    // $6 (index 5) is observed_at: must be strict ISO UTC, never "Sun Dec 13 2026..."
    expect(verificationInsertParams[0][5]).toBe('2026-12-13T17:02:25.117Z');
  });

  it('exposes only jumia and amazon in /scraping/sources and rejects removed stores', async () => {
    const sourcesRes = await fetch(`${baseUrl}/scraping/sources`);
    expect(sourcesRes.status).toBe(200);
    const sources = (await sourcesRes.json()) as Array<{ id: string }>;
    expect(sources.map((s) => s.id).sort()).toEqual(['amazon', 'jumia']);

    const badSourceRes = await fetch(`${baseUrl}/scraping/jobs`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${TEST_API_KEY}`,
      },
      body: JSON.stringify({ source: 'ultrapc', max_pages: 1 }),
    });
    expect(badSourceRes.status).toBe(400);
  });

  it('imports authorized local Amazon HTML, JSON, and CSV snapshots without bypassing ToS', async () => {
    const sampleHtml = `
      <div data-asin="B0CL5KNB9M">
        <span class="brand-name">Logitech</span>
        <h2><a href="/dp/B0CL5KNB9M">Logitech MX Master 3S</a></h2>
        <span class="a-price"><span class="a-offscreen">99,99 €</span></span>
      </div>
      <div data-asin="B0BADPRICE">
        <h2><a href="/dp/B0BADPRICE">Invalid Item</a></h2>
        <span class="a-price"><span class="a-offscreen">-15 €</span></span>
      </div>
    `;
    const htmlRes = await fetch(`${baseUrl}/scraping/import/amazon`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${TEST_API_KEY}`,
      },
      body: JSON.stringify({
        filename: 'amazon_snapshot.html',
        content: sampleHtml,
      }),
    });
    expect(htmlRes.status).toBe(201);
    const htmlJob = (await htmlRes.json()) as {
      source: string;
      products_collected: number;
      rejected_count: number;
      status: string;
    };
    expect(htmlJob.source).toBe('amazon');
    expect(htmlJob.products_collected).toBe(1);
    expect(htmlJob.rejected_count).toBe(1);
    expect(htmlJob.status).toBe('partial_success');

    const jsonRes = await fetch(`${baseUrl}/scraping/import/amazon`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${TEST_API_KEY}`,
      },
      body: JSON.stringify({
        filename: 'amazon_export.json',
        content: JSON.stringify([
          {
            asin: 'B09XS7JWHH',
            title: 'Sony WH-1000XM5',
            current_price: 329.0,
            currency: 'EUR',
            product_url: 'https://www.amazon.fr/dp/B09XS7JWHH',
          },
        ]),
      }),
    });
    expect(jsonRes.status).toBe(201);
    const jsonJob = (await jsonRes.json()) as { products_collected: number; source: string };
    expect(jsonJob.source).toBe('amazon');
    expect(jsonJob.products_collected).toBe(1);

    const csvRes = await fetch(`${baseUrl}/scraping/import/amazon`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${TEST_API_KEY}`,
      },
      body: JSON.stringify({
        filename: 'amazon_export.csv',
        content: 'asin,title,price,currency\nB0TESTCSV1,Test Cable,12.50,EUR\nB0BADCSV,Zero Price,0,EUR',
      }),
    });
    expect(csvRes.status).toBe(201);
    const csvJob = (await csvRes.json()) as {
      products_collected: number;
      rejected_count: number;
    };
    expect(csvJob.products_collected).toBe(1);
    expect(csvJob.rejected_count).toBe(1);
  });

  it('imports single Amazon /dp/ASIN product detail page HTML and rejects homepage HTML clearly', async () => {
    const dpHtml = `
      <html>
        <head>
          <link rel="canonical" href="https://www.amazon.com/dp/B0D1XD1ZV3" />
        </head>
        <body>
          <input id="ASIN" value="B0D1XD1ZV3" />
          <span id="productTitle">Apple AirPods Pro 2 Wireless Earbuds</span>
          <a id="bylineInfo">Visit the Apple Store</a>
          <div id="corePriceDisplay_desktop_feature_div">
            <span class="a-price"><span class="a-offscreen">$189.99</span></span>
          </div>
          <div id="availability"><span>In Stock</span></div>
          <img id="landingImage" src="https://m.media-amazon.com/images/I/61f1YfTkTDL._AC_SL1500_.jpg" />
          <div id="feature-bullets">
            <ul>
              <li><span class="a-list-item">Active Noise Cancellation</span></li>
            </ul>
          </div>
        </body>
      </html>
    `;
    const dpRes = await fetch(`${baseUrl}/scraping/import/amazon`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${TEST_API_KEY}`,
      },
      body: JSON.stringify({
        filename: 'airpods_dp.html',
        content: dpHtml,
      }),
    });
    expect(dpRes.status).toBe(201);
    const dpJob = (await dpRes.json()) as {
      source: string;
      products_collected: number;
      status: string;
    };
    expect(dpJob.source).toBe('amazon');
    expect(dpJob.products_collected).toBe(1);
    expect(dpJob.status).toBe('partial_success');

    const homeRes = await fetch(`${baseUrl}/scraping/import/amazon`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${TEST_API_KEY}`,
      },
      body: JSON.stringify({
        filename: 'amazon_home.html',
        content: '<html><head><title>Amazon.com</title></head><body><h1>Categories</h1></body></html>',
      }),
    });
    expect(homeRes.status).toBe(201);
    const homeJob = (await homeRes.json()) as {
      products_collected: number;
      status: string;
      errors: string | null;
    };
    expect(homeJob.products_collected).toBe(0);
    expect(homeJob.status).toBe('failed');
    expect(homeJob.errors || '').toContain('/dp/ASIN');
  });

  it('extracts a single Jumia product page via POST /scraping/extract-product', async () => {
    const singleProductHtml = `
      <html>
        <head>
          <link rel="canonical" href="https://www.jumia.ma/test-smartphone-5g-12345.html" />
        </head>
        <body>
          <div data-sku="SKU-PHONE-99"></div>
          <h1 class="-fs20">Test Smartphone 5G 128Go</h1>
          <div class="-pvxs"><a href="/samsung/">Samsung</a></div>
          <span class="-b -fs24">1,499.00 Dhs</span>
          <div class="stock"><span>En stock</span></div>
          <img id="imgs" data-src="https://ma.jumia.is/images/phone.jpg" />
        </body>
      </html>
    `;

    setScraperTestHooks({
      minDelayMs: 0,
      fetcher: async (url: string) => {
        if (url.endsWith('/robots.txt')) return makeResponse(200, 'User-agent: *\nAllow: /\n');
        return makeResponse(200, singleProductHtml);
      },
    });

    const res = await fetch(`${baseUrl}/scraping/extract-product`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${TEST_API_KEY}`,
      },
      body: JSON.stringify({ url: 'https://www.jumia.ma/test-smartphone-5g-12345.html' }),
    });

    expect(res.status).toBe(200);
    const body = (await res.json()) as {
      products_collected: number;
      product: { name: string; brand: string; latest_price: number; availability: string } | null;
    };
    expect(body.products_collected).toBe(1);
    expect(body.product).not.toBeNull();
    expect(body.product?.name).toBe('Test Smartphone 5G 128Go');
    expect(body.product?.latest_price).toBe(1499);
    expect(body.product?.availability).toBe('in_stock');
  });
});
