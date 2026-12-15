// @vitest-environment happy-dom
import '@testing-library/jest-dom/vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ScrapingJobDetailRecord, ScrapingJobRecord } from '../types';
import { intelligenceService } from '../services/intelligenceService';
import {
  useScrapingMonitor,
  type EventSourceLike,
} from '../hooks/useScrapingMonitor';
import { ScrapingMonitorPanel } from '../components/scraping/ScrapingMonitorPanel';
import { DataSourcesPage } from '../pages/DataSourcesPage';

class MockEventSource implements EventSourceLike {
  static instances: MockEventSource[] = [];
  readyState = 0;
  url: string;
  onopen: ((ev: Event) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  private listeners = new Map<string, Array<(ev: MessageEvent) => void>>();
  closed = false;

  constructor(url: string) {
    this.url = url;
    MockEventSource.instances.push(this);
  }

  addEventListener(type: string, listener: (ev: MessageEvent) => void): void {
    const arr = this.listeners.get(type) ?? [];
    arr.push(listener);
    this.listeners.set(type, arr);
  }

  emitOpen(): void {
    this.readyState = 1;
    this.onopen?.(new Event('open'));
  }

  emitError(): void {
    this.readyState = 2;
    this.onerror?.(new Event('error'));
  }

  emitSse(eventType: string, payload: Record<string, unknown>): void {
    const msg = new MessageEvent(eventType, { data: JSON.stringify(payload) });
    for (const fn of this.listeners.get(eventType) ?? []) {
      fn(msg);
    }
  }

  close(): void {
    this.closed = true;
    this.readyState = 2;
  }
}

function MonitorHarness({
  apiBaseUrl = '/api/v1',
  initialJob,
}: {
  apiBaseUrl?: string;
  initialJob?: ScrapingJobRecord;
}) {
  const monitor = useScrapingMonitor({
    apiBaseUrl,
    eventSourceFactory: (url) => new MockEventSource(url),
    reconnectBaseDelayMs: 20,
    maxReconnectAttempts: 3,
  });

  return (
    <div>
      {initialJob && (
        <button
          type="button"
          onClick={() => {
            void monitor.attachJob(initialJob, true);
          }}
        >
          Attach
        </button>
      )}
      <ScrapingMonitorPanel
        lang="en"
        job={monitor.job}
        events={monitor.events}
        connectionState={monitor.connectionState}
        reconnectAttempt={monitor.reconnectAttempt}
        streamError={monitor.streamError}
        elapsedSeconds={monitor.elapsedSeconds}
        onReconnect={() => {
          void monitor.reconnect();
        }}
      />
    </div>
  );
}

describe('Frontend Real-Time Scraping Monitor', () => {
  beforeEach(() => {
    MockEventSource.instances = [];
    window.localStorage.clear();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('streams live events into counters, indeterminate/measurable progress, and event log', async () => {
    const runningJob: ScrapingJobRecord = {
      id: 401,
      source: 'ultrapc',
      status: 'running',
      monitorStatus: 'RUNNING',
      startedAt: '2026-12-14T10:00:00.000Z',
      finishedAt: null,
      productsCollected: 0,
      productsExamined: 0,
      pricesDetected: 0,
      priceChanges: 0,
      pricesUnchanged: 0,
      rejectedCount: 0,
      verificationWrites: 0,
      pagesVisited: 0,
      errors: null,
      currentActivity: 'Job #401 created',
      progress: { current: 0, total: null, measurable: false, pct: null },
    };

    const initialDetail: ScrapingJobDetailRecord = {
      ...runningJob,
      lastSeq: 1,
      events: [],
    };
    const finalDetail: ScrapingJobDetailRecord = {
      ...runningJob,
      status: 'completed',
      monitorStatus: 'SUCCESS',
      finishedAt: '2026-12-14T10:00:05.000Z',
      durationSeconds: 5.0,
      productsCollected: 2,
      productsExamined: 2,
      pricesDetected: 2,
      priceChanges: 1,
      pricesUnchanged: 1,
      rejectedCount: 0,
      verificationWrites: 2,
      pagesVisited: 1,
      progress: { current: 1, total: 1, measurable: true, pct: 100 },
      lastSeq: 4,
      events: [
        {
          seq: 1,
          event: 'job_created',
          jobId: 401,
          source: 'ultrapc',
          status: 'running',
          monitorStatus: 'RUNNING',
          timestamp: '2026-12-14T10:00:00.000Z',
          activity: 'Job #401 created',
          counters: {
            products_examined: 0,
            prices_detected: 0,
            price_changes: 0,
            prices_unchanged: 0,
            rejected_count: 0,
            verification_writes: 0,
            pages_visited: 0,
          },
          progress: { current: 0, total: null, measurable: false, pct: null },
          data: {},
        },
        {
          seq: 2,
          event: 'page_visited',
          jobId: 401,
          source: 'ultrapc',
          status: 'running',
          monitorStatus: 'RUNNING',
          timestamp: '2026-12-14T10:00:01.000Z',
          activity: 'Page 1 fetched',
          counters: {
            products_examined: 0,
            prices_detected: 0,
            price_changes: 0,
            prices_unchanged: 0,
            rejected_count: 0,
            verification_writes: 0,
            pages_visited: 1,
          },
          progress: { current: 1, total: 1, measurable: true, pct: 100 },
          data: { page: 1 },
        },
        {
          seq: 3,
          event: 'price_changed',
          jobId: 401,
          source: 'ultrapc',
          status: 'running',
          monitorStatus: 'RUNNING',
          timestamp: '2026-12-14T10:00:03.000Z',
          activity: 'Price changed for Laptop Pro',
          counters: {
            products_examined: 2,
            prices_detected: 2,
            price_changes: 1,
            prices_unchanged: 1,
            rejected_count: 0,
            verification_writes: 2,
            pages_visited: 1,
          },
          progress: { current: 1, total: 1, measurable: true, pct: 100 },
          data: { previous_price: 8200, new_price: 7990, currency: 'MAD' },
        },
        {
          seq: 4,
          event: 'job_completed',
          jobId: 401,
          source: 'ultrapc',
          status: 'completed',
          monitorStatus: 'SUCCESS',
          timestamp: '2026-12-14T10:00:05.000Z',
          activity: 'Collection finished (SUCCESS)',
          counters: {
            products_examined: 2,
            prices_detected: 2,
            price_changes: 1,
            prices_unchanged: 1,
            rejected_count: 0,
            verification_writes: 2,
            pages_visited: 1,
          },
          progress: { current: 1, total: 1, measurable: true, pct: 100 },
          data: { products_collected: 2 },
        },
      ],
    };

    vi.spyOn(intelligenceService, 'getActiveScrapingJobs').mockResolvedValue([]);
    const detailSpy = vi
      .spyOn(intelligenceService, 'getScrapingJobDetail')
      .mockResolvedValueOnce(initialDetail)
      .mockResolvedValueOnce(finalDetail);

    render(<MonitorHarness initialJob={runningJob} />);
    fireEvent.click(screen.getByText('Attach'));

    await waitFor(() => expect(MockEventSource.instances.length).toBe(1));
    const es = MockEventSource.instances[0];

    act(() => {
      es.emitOpen();
    });

    expect(screen.getByTestId('monitor-sse-state')).toHaveTextContent('SSE LIVE');
    expect(screen.getByTestId('monitor-progress-label')).toHaveTextContent('Indeterminate');

    act(() => {
      es.emitSse('page_visited', {
        seq: 2,
        event: 'page_visited',
        job_id: 401,
        source: 'ultrapc',
        status: 'running',
        monitor_status: 'RUNNING',
        timestamp: '2026-12-14T10:00:01.000Z',
        activity: 'Page 1 fetched',
        counters: {
          products_examined: 0,
          prices_detected: 0,
          price_changes: 0,
          prices_unchanged: 0,
          rejected_count: 0,
          verification_writes: 0,
          pages_visited: 1,
        },
        progress: { current: 1, total: 1, measurable: true, pct: 100 },
        data: { page: 1 },
      });
    });

    expect(screen.getByTestId('monitor-progress-label')).toHaveTextContent('1 / 1 (100.0%)');
    expect(screen.getByTestId('counter-pages_visited')).toHaveTextContent('1');

    act(() => {
      es.emitSse('job_completed', {
        seq: 4,
        event: 'job_completed',
        job_id: 401,
        source: 'ultrapc',
        status: 'completed',
        monitor_status: 'SUCCESS',
        timestamp: '2026-12-14T10:00:05.000Z',
        activity: 'Collection finished (SUCCESS)',
        counters: {
          products_examined: 2,
          prices_detected: 2,
          price_changes: 1,
          prices_unchanged: 1,
          rejected_count: 0,
          verification_writes: 2,
          pages_visited: 1,
        },
        progress: { current: 1, total: 1, measurable: true, pct: 100 },
        data: { products_collected: 2 },
      });
    });

    await waitFor(() => expect(detailSpy).toHaveBeenCalledTimes(2));
    expect(screen.getByTestId('monitor-job-status')).toHaveTextContent('SUCCESS');
    expect(screen.getByTestId('counter-products_examined')).toHaveTextContent('2');
    expect(screen.getByTestId('counter-price_changes')).toHaveTextContent('1');
    expect(screen.getByTestId('counter-verification_writes')).toHaveTextContent('2');
    expect(screen.getByTestId('monitor-event-log')).toHaveTextContent('Price changed for Laptop Pro');
  });

  it('recovers active job on mount and reconnects safely with after_seq after SSE drop', async () => {
    const activeJob: ScrapingJobRecord = {
      id: 505,
      source: 'authorized_catalog',
      status: 'running',
      monitorStatus: 'RUNNING',
      startedAt: '2026-12-14T10:00:00.000Z',
      finishedAt: null,
      productsCollected: 0,
      productsExamined: 3,
      pricesDetected: 3,
      priceChanges: 0,
      pricesUnchanged: 3,
      rejectedCount: 0,
      verificationWrites: 3,
      pagesVisited: 1,
      errors: null,
      currentActivity: 'Examining page 1',
      progress: { current: 1, total: 2, measurable: true, pct: 50 },
    };

    const initialDetail: ScrapingJobDetailRecord = {
      ...activeJob,
      lastSeq: 5,
      events: [
        {
          seq: 5,
          event: 'page_visited',
          jobId: 505,
          source: 'authorized_catalog',
          status: 'running',
          monitorStatus: 'RUNNING',
          timestamp: '2026-12-14T10:00:02.000Z',
          activity: 'Examining page 1',
          counters: {
            products_examined: 3,
            prices_detected: 3,
            price_changes: 0,
            prices_unchanged: 3,
            rejected_count: 0,
            verification_writes: 3,
            pages_visited: 1,
          },
          progress: { current: 1, total: 2, measurable: true, pct: 50 },
          data: { page: 1 },
        },
      ],
    };

    const recoveredDetail: ScrapingJobDetailRecord = {
      ...activeJob,
      pagesVisited: 2,
      lastSeq: 6,
      events: [
        {
          seq: 6,
          event: 'page_visited',
          jobId: 505,
          source: 'authorized_catalog',
          status: 'running',
          monitorStatus: 'RUNNING',
          timestamp: '2026-12-14T10:00:04.000Z',
          activity: 'Examining page 2',
          counters: {
            products_examined: 5,
            prices_detected: 5,
            price_changes: 1,
            prices_unchanged: 4,
            rejected_count: 0,
            verification_writes: 5,
            pages_visited: 2,
          },
          progress: { current: 2, total: 2, measurable: true, pct: 100 },
          data: { page: 2 },
        },
      ],
    };

    vi.spyOn(intelligenceService, 'getActiveScrapingJobs').mockResolvedValue([activeJob]);
    const detailSpy = vi
      .spyOn(intelligenceService, 'getScrapingJobDetail')
      .mockResolvedValueOnce(initialDetail)
      .mockResolvedValueOnce(recoveredDetail);

    render(<MonitorHarness />);

    await waitFor(() => expect(MockEventSource.instances.length).toBe(1));
    expect(MockEventSource.instances[0].url).toContain('/scraping/jobs/505/events?after_seq=5');

    // Simulate network drop on SSE stream
    act(() => {
      MockEventSource.instances[0].emitError();
    });

    await waitFor(() => expect(detailSpy).toHaveBeenCalledWith(505, 5, '/api/v1'));
    await waitFor(() => expect(MockEventSource.instances.length).toBe(2), { timeout: 1500 });
    expect(MockEventSource.instances[1].url).toContain('/scraping/jobs/505/events?after_seq=6');
    expect(screen.getByTestId('counter-pages_visited')).toHaveTextContent('2');
  });

  it('prevents duplicate runs on DataSourcesPage and keeps Amazon BLOCKED', async () => {
    vi.spyOn(intelligenceService, 'getActiveScrapingJobs').mockResolvedValue([]);
    vi.spyOn(intelligenceService, 'getLiveScrapingSources').mockResolvedValue([
      {
        id: 'authorized_catalog',
        name: 'Books to Scrape',
        platform: 'BooksToScrape',
        baseUrl: 'https://books.toscrape.com',
        automationPolicy: 'Public',
        scraperMode: 'AuthorizedSourceScraper',
        isExecutable: true,
        enabled: true,
        connectionStatus: 'ready',
        monitorStatus: 'ACTIVE',
        intervalSeconds: 900,
        lastCollectedAt: null,
        productsScraped: 10,
        lastJobStatus: null,
        activeJobId: 900,
        notes: 'OK',
      },
      {
        id: 'amazon',
        name: 'Amazon',
        platform: 'Amazon',
        baseUrl: 'https://www.amazon.fr',
        automationPolicy: 'PA-API 5.0 required',
        scraperMode: 'AmazonScraper',
        isExecutable: false,
        enabled: false,
        connectionStatus: 'blocked_policy',
        monitorStatus: 'BLOCKED',
        intervalSeconds: 3600,
        lastCollectedAt: null,
        productsScraped: 0,
        lastJobStatus: 'blocked_policy',
        notes: 'Blocked',
      },
    ]);
    vi.spyOn(intelligenceService, 'getLiveScrapingJobs').mockResolvedValue([]);
    vi.spyOn(intelligenceService, 'checkBackendHealth').mockResolvedValue({
      status: 'ok',
      app_name: 'Test',
      environment: 'test',
      database: { connected: true, dialect: 'postgresql', provider: 'neon' },
      scheduler_running: false,
      timestamp: '2026-12-14T10:00:00.000Z',
    });
    vi.spyOn(intelligenceService, 'getDashboardRefreshStatus').mockResolvedValue(null as never);

    render(<DataSourcesPage lang="en" apiBaseUrl="/api/v1" />);

    await waitFor(() => expect(screen.getByText('Books to Scrape')).toBeInTheDocument());

    // Source already has activeJobId=900 -> its Run button must show Running… and be disabled,
    // and Amazon must show BLOCKED and be disabled.
    const blockedButton = screen.getByRole('button', { name: /BLOCKED/i });
    expect(blockedButton).toBeDisabled();

    const activeTriggerButtons = screen.getAllByRole('button', { name: /Running…/i });
    expect(activeTriggerButtons.length).toBeGreaterThanOrEqual(1);
    expect(activeTriggerButtons[0]).toBeDisabled();
  });
});
