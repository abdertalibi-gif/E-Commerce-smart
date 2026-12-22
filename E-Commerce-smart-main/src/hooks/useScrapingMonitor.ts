import { useCallback, useEffect, useRef, useState } from 'react';
import type {
  ScrapingEventType,
  ScrapingJobDetailRecord,
  ScrapingJobEventRecord,
  ScrapingJobRecord,
} from '../types';
import { intelligenceService, mapBackendScrapingEvent } from '../services/intelligenceService';

export type SSEConnectionState =
  | 'idle'
  | 'connecting'
  | 'connected'
  | 'reconnecting'
  | 'closed'
  | 'error';

export interface EventSourceLike {
  readyState: number;
  onopen: ((ev: Event) => void) | null;
  onerror: ((ev: Event) => void) | null;
  addEventListener(type: string, listener: (ev: MessageEvent) => void): void;
  removeEventListener?(type: string, listener: (ev: MessageEvent) => void): void;
  close(): void;
}

export type EventSourceFactory = (url: string) => EventSourceLike;

const SCRAPING_EVENT_TYPES: ScrapingEventType[] = [
  'job_created',
  'job_started',
  'page_visited',
  'product_examined',
  'price_detected',
  'price_changed',
  'observation_persisted',
  'warning',
  'error',
  'job_completed',
];

const LAST_MONITOR_JOB_KEY = 'sei_last_monitor_job_id';

function saveLastMonitorJobId(jobId: number): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(LAST_MONITOR_JOB_KEY, String(jobId));
  } catch {
    // ignore storage quota errors
  }
}

function readLastMonitorJobId(): number | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = window.localStorage.getItem(LAST_MONITOR_JOB_KEY);
    if (!raw) return null;
    const parsed = Number(raw);
    return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
  } catch {
    return null;
  }
}

export interface UseScrapingMonitorOptions {
  apiBaseUrl: string;
  onJobFinished?: (job: ScrapingJobRecord) => void;
  eventSourceFactory?: EventSourceFactory;
  reconnectBaseDelayMs?: number;
  maxReconnectAttempts?: number;
}

export interface UseScrapingMonitorResult {
  job: ScrapingJobRecord | null;
  events: ScrapingJobEventRecord[];
  connectionState: SSEConnectionState;
  reconnectAttempt: number;
  streamError: string | null;
  elapsedSeconds: number | null;
  attachJob: (jobRecord: ScrapingJobRecord, resetEvents?: boolean) => Promise<void>;
  inspectJobById: (jobId: number) => Promise<void>;
  reconnect: () => Promise<void>;
  discoverJobs: () => Promise<void>;
}

const defaultEventSourceFactory: EventSourceFactory = (url: string) => new EventSource(url);

export function useScrapingMonitor({
  apiBaseUrl,
  onJobFinished,
  eventSourceFactory = defaultEventSourceFactory,
  reconnectBaseDelayMs = 1000,
  maxReconnectAttempts = 12,
}: UseScrapingMonitorOptions): UseScrapingMonitorResult {
  const [job, setJob] = useState<ScrapingJobRecord | null>(null);
  const [events, setEvents] = useState<ScrapingJobEventRecord[]>([]);
  const [connectionState, setConnectionState] = useState<SSEConnectionState>('idle');
  const [reconnectAttempt, setReconnectAttempt] = useState(0);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState<number | null>(null);

  const esRef = useRef<EventSourceLike | null>(null);
  const reconnectTimerRef = useRef<number | null>(null);
  const lastSeqRef = useRef<number>(0);
  const seenSeqsRef = useRef<Set<number>>(new Set());
  const currentJobIdRef = useRef<number | null>(null);
  const jobStatusRef = useRef<string | null>(null);
  const mountedRef = useRef(true);
  const onJobFinishedRef = useRef(onJobFinished);
  onJobFinishedRef.current = onJobFinished;
  const eventSourceFactoryRef = useRef(eventSourceFactory);
  eventSourceFactoryRef.current = eventSourceFactory;

  const closeStream = useCallback(() => {
    if (reconnectTimerRef.current !== null) {
      window.clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
    if (esRef.current) {
      esRef.current.onopen = null;
      esRef.current.onerror = null;
      esRef.current.close();
      esRef.current = null;
    }
  }, []);

  const applyEventToState = useCallback((ev: ScrapingJobEventRecord) => {
    if (!mountedRef.current) return;
    if (seenSeqsRef.current.has(ev.seq)) return;
    seenSeqsRef.current.add(ev.seq);
    if (ev.seq > lastSeqRef.current) {
      lastSeqRef.current = ev.seq;
    }

    setEvents((prev) => {
      const next = [...prev, ev];
      return next.length > 500 ? next.slice(-500) : next;
    });

    jobStatusRef.current = ev.status;
    setJob((prev) => {
      const base: ScrapingJobRecord = prev ?? {
        id: ev.jobId,
        source: ev.source,
        status: ev.status,
        monitorStatus: ev.monitorStatus,
        startedAt: ev.timestamp,
        finishedAt: null,
        productsCollected: 0,
        errors: null,
      };
      const isCompleted = ev.event === 'job_completed';
      const finishedAt = isCompleted ? ev.timestamp : base.finishedAt;
      const errMsg =
        typeof ev.data?.error === 'string'
          ? ev.data.error
          : typeof ev.data?.errors === 'string'
            ? ev.data.errors
            : base.errors;
      const updated: ScrapingJobRecord = {
        ...base,
        status: ev.status,
        monitorStatus: ev.monitorStatus,
        heartbeatAt: ev.timestamp,
        lastCheckedAt: ev.timestamp,
        finishedAt,
        productsCollected:
          typeof ev.data?.products_collected === 'number'
            ? ev.data.products_collected
            : ev.counters.verification_writes > 0
              ? ev.counters.verification_writes
              : base.productsCollected,
        productsExamined: ev.counters.products_examined,
        pricesDetected: ev.counters.prices_detected,
        priceChanges: ev.counters.price_changes,
        pricesUnchanged: ev.counters.prices_unchanged,
        rejectedCount: ev.counters.rejected_count,
        verificationWrites: ev.counters.verification_writes,
        pagesVisited: ev.counters.pages_visited,
        currentActivity: ev.activity,
        progress: ev.progress,
        errors: errMsg,
      };
      return updated;
    });
  }, []);

  const mergeDetail = useCallback((detail: ScrapingJobDetailRecord, replaceEvents = false) => {
    if (!mountedRef.current) return;
    currentJobIdRef.current = detail.id;
    jobStatusRef.current = detail.status;
    setJob(detail);

    if (detail.elapsedSeconds != null) {
      setElapsedSeconds(detail.elapsedSeconds);
    } else if (detail.startedAt) {
      const endMs = detail.finishedAt ? Date.parse(detail.finishedAt) : Date.now();
      setElapsedSeconds(Number(Math.max(0, (endMs - Date.parse(detail.startedAt)) / 1000).toFixed(1)));
    }

    if (replaceEvents) {
      seenSeqsRef.current = new Set(detail.events.map((e) => e.seq));
      lastSeqRef.current = detail.lastSeq || (detail.events[detail.events.length - 1]?.seq ?? 0);
      setEvents(detail.events);
    } else if (detail.events.length > 0) {
      const fresh = detail.events.filter((e) => !seenSeqsRef.current.has(e.seq));
      if (fresh.length > 0) {
        for (const e of fresh) {
          seenSeqsRef.current.add(e.seq);
          if (e.seq > lastSeqRef.current) lastSeqRef.current = e.seq;
        }
        setEvents((prev) => {
          const next = [...prev, ...fresh];
          return next.length > 500 ? next.slice(-500) : next;
        });
      }
    }
    if (detail.lastSeq > lastSeqRef.current) {
      lastSeqRef.current = detail.lastSeq;
    }
  }, []);

  const connectStreamRef = useRef<(jobId: number, attempt?: number) => void>(() => {});

  const handleDisconnectAndRecover = useCallback(
    async (jobId: number, currentAttempt: number) => {
      if (!mountedRef.current || currentJobIdRef.current !== jobId) return;
      closeStream();

      if (jobStatusRef.current && jobStatusRef.current !== 'running') {
        setConnectionState('closed');
        return;
      }

      const nextAttempt = currentAttempt + 1;
      setReconnectAttempt(nextAttempt);
      setConnectionState('reconnecting');

      try {
        const detail = await intelligenceService.getScrapingJobDetail(
          jobId,
          lastSeqRef.current,
          apiBaseUrl
        );
        if (!mountedRef.current || currentJobIdRef.current !== jobId) return;
        mergeDetail(detail, false);

        if (detail.status !== 'running') {
          setConnectionState('closed');
          setStreamError(null);
          onJobFinishedRef.current?.(detail);
          return;
        }
      } catch (err: unknown) {
        if (!mountedRef.current || currentJobIdRef.current !== jobId) return;
        setStreamError(
          err instanceof Error ? err.message : 'Erreur lors du rechargement de la collecte.'
        );
      }

      if (nextAttempt > maxReconnectAttempts) {
        setConnectionState('error');
        setStreamError(
          'Connexion SSE interrompue après plusieurs tentatives. Utilisez « Reconnecter ».'
        );
        return;
      }

      const delayMs = Math.min(
        8000,
        reconnectBaseDelayMs * Math.pow(2, Math.min(nextAttempt - 1, 3))
      );
      reconnectTimerRef.current = window.setTimeout(() => {
        if (!mountedRef.current || currentJobIdRef.current !== jobId) return;
        connectStreamRef.current(jobId, nextAttempt);
      }, delayMs);
    },
    [apiBaseUrl, closeStream, maxReconnectAttempts, mergeDetail, reconnectBaseDelayMs]
  );

  const connectStream = useCallback(
    (jobId: number, attempt = 0) => {
      if (!mountedRef.current) return;
      closeStream();

      if (
        typeof EventSource === 'undefined' &&
        eventSourceFactoryRef.current === defaultEventSourceFactory
      ) {
        setConnectionState('error');
        setStreamError('EventSource non supporté dans cet environnement.');
        return;
      }

      const url = intelligenceService.buildScrapingEventsUrl(
        jobId,
        lastSeqRef.current,
        apiBaseUrl
      );
      setConnectionState(attempt > 0 ? 'reconnecting' : 'connecting');

      const es = eventSourceFactoryRef.current(url);
      esRef.current = es;

      es.onopen = () => {
        if (!mountedRef.current || currentJobIdRef.current !== jobId) return;
        setConnectionState('connected');
        setReconnectAttempt(0);
        setStreamError(null);
      };

      const onSseMessage = (msg: MessageEvent) => {
        if (!mountedRef.current || currentJobIdRef.current !== jobId) return;
        try {
          const parsed = JSON.parse(String(msg.data));
          const ev = mapBackendScrapingEvent(parsed);
          applyEventToState(ev);

          if (ev.event === 'job_completed') {
            closeStream();
            setConnectionState('closed');
            void intelligenceService
              .getScrapingJobDetail(jobId, 0, apiBaseUrl)
              .then((detail) => {
                if (!mountedRef.current || currentJobIdRef.current !== jobId) return;
                mergeDetail(detail, true);
                onJobFinishedRef.current?.(detail);
              })
              .catch(() => {
                onJobFinishedRef.current?.({
                  id: ev.jobId,
                  source: ev.source,
                  status: ev.status,
                  monitorStatus: ev.monitorStatus,
                  startedAt: ev.timestamp,
                  finishedAt: ev.timestamp,
                  productsCollected: ev.counters.verification_writes,
                  errors: null,
                });
              });
          }
        } catch {
          // Ignore non-JSON heartbeat/comment frames
        }
      };

      for (const evType of SCRAPING_EVENT_TYPES) {
        es.addEventListener(evType, onSseMessage);
      }

      es.onerror = () => {
        if (!mountedRef.current || currentJobIdRef.current !== jobId) return;
        void handleDisconnectAndRecover(jobId, attempt);
      };
    },
    [
      apiBaseUrl,
      applyEventToState,
      closeStream,
      handleDisconnectAndRecover,
      mergeDetail,
    ]
  );

  connectStreamRef.current = connectStream;

  const attachJob = useCallback(
    async (jobRecord: ScrapingJobRecord, resetEvents = true) => {
      closeStream();
      saveLastMonitorJobId(jobRecord.id);
      currentJobIdRef.current = jobRecord.id;
      jobStatusRef.current = jobRecord.status;
      setStreamError(null);
      setReconnectAttempt(0);

      if (resetEvents) {
        seenSeqsRef.current = new Set();
        lastSeqRef.current = 0;
        setEvents([]);
      }

      setJob(jobRecord);
      setElapsedSeconds(jobRecord.elapsedSeconds ?? 0);

      try {
        const detail = await intelligenceService.getScrapingJobDetail(
          jobRecord.id,
          0,
          apiBaseUrl
        );
        if (!mountedRef.current || currentJobIdRef.current !== jobRecord.id) return;
        mergeDetail(detail, true);

        if (detail.status === 'running') {
          connectStream(detail.id, 0);
        } else {
          setConnectionState('closed');
        }
      } catch {
        if (!mountedRef.current || currentJobIdRef.current !== jobRecord.id) return;
        if (jobRecord.status === 'running') {
          connectStream(jobRecord.id, 0);
        } else {
          setConnectionState('closed');
        }
      }
    },
    [apiBaseUrl, closeStream, connectStream, mergeDetail]
  );

  const inspectJobById = useCallback(
    async (jobId: number) => {
      closeStream();
      saveLastMonitorJobId(jobId);
      currentJobIdRef.current = jobId;
      seenSeqsRef.current = new Set();
      lastSeqRef.current = 0;
      setEvents([]);
      setStreamError(null);
      setReconnectAttempt(0);

      const detail = await intelligenceService.getScrapingJobDetail(jobId, 0, apiBaseUrl);
      if (!mountedRef.current || currentJobIdRef.current !== jobId) return;
      mergeDetail(detail, true);
      if (detail.status === 'running') {
        connectStream(detail.id, 0);
      } else {
        setConnectionState('closed');
      }
    },
    [apiBaseUrl, closeStream, connectStream, mergeDetail]
  );

  const discoverJobs = useCallback(async () => {
    try {
      const active = await intelligenceService.getActiveScrapingJobs(apiBaseUrl);
      if (!mountedRef.current) return;
      const savedId = readLastMonitorJobId();

      if (active.length > 0) {
        const preferred = (savedId ? active.find((j) => j.id === savedId) : null) ?? active[0];
        if (currentJobIdRef.current !== preferred.id || jobStatusRef.current !== 'running') {
          await inspectJobById(preferred.id);
        }
        return;
      }

      if (savedId && currentJobIdRef.current === null) {
        await inspectJobById(savedId);
      }
    } catch {
      // Ignore discovery errors if backend is temporarily unreachable
    }
  }, [apiBaseUrl, inspectJobById]);

  const reconnect = useCallback(async () => {
    const jobId = currentJobIdRef.current;
    if (!jobId) {
      await discoverJobs();
      return;
    }
    setStreamError(null);
    setReconnectAttempt(0);
    try {
      const detail = await intelligenceService.getScrapingJobDetail(
        jobId,
        lastSeqRef.current,
        apiBaseUrl
      );
      if (!mountedRef.current) return;
      mergeDetail(detail, false);
      if (detail.status === 'running') {
        connectStream(jobId, 0);
      } else {
        setConnectionState('closed');
      }
    } catch (err: unknown) {
      setConnectionState('error');
      setStreamError(err instanceof Error ? err.message : 'Échec de reconnexion.');
    }
  }, [apiBaseUrl, connectStream, discoverJobs, mergeDetail]);

  // Live elapsed timer ONLY while job is actively running
  useEffect(() => {
    if (!job) {
      setElapsedSeconds(null);
      return;
    }
    if (job.status !== 'running') {
      if (job.durationSeconds != null) {
        setElapsedSeconds(job.durationSeconds);
      } else if (job.elapsedSeconds != null) {
        setElapsedSeconds(job.elapsedSeconds);
      } else if (job.finishedAt && job.startedAt) {
        setElapsedSeconds(
          Number(Math.max(0, (Date.parse(job.finishedAt) - Date.parse(job.startedAt)) / 1000).toFixed(1))
        );
      }
      return;
    }

    const updateTick = () => {
      const elapsed = Math.max(0, (Date.now() - Date.parse(job.startedAt)) / 1000);
      setElapsedSeconds(Number(elapsed.toFixed(1)));
    };
    updateTick();
    const timer = window.setInterval(updateTick, 1000);
    return () => window.clearInterval(timer);
  }, [job?.id, job?.status, job?.startedAt, job?.finishedAt, job?.durationSeconds, job?.elapsedSeconds]);

  const discoverJobsRef = useRef(discoverJobs);
  discoverJobsRef.current = discoverJobs;

  // Recover active or last job on mount / API base change
  useEffect(() => {
    mountedRef.current = true;
    void discoverJobsRef.current();
    return () => {
      mountedRef.current = false;
      closeStream();
    };
  }, [apiBaseUrl, closeStream]);

  return {
    job,
    events,
    connectionState,
    reconnectAttempt,
    streamError,
    elapsedSeconds,
    attachJob,
    inspectJobById,
    reconnect,
    discoverJobs,
  };
}
