import { useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  Radio,
  RefreshCw,
  ShieldAlert,
  WifiOff,
  XCircle,
} from 'lucide-react';
import type { Language, ScrapingJobEventRecord, ScrapingJobRecord } from '../../types';
import type { SSEConnectionState } from '../../hooks/useScrapingMonitor';
import { formatDateShort } from '../../lib/utils';
import { Card, CardContent, CardHeader, CardTitle } from '../ui/card';
import { Button } from '../ui/button';

function formatElapsed(seconds: number | null): string {
  if (seconds == null || !Number.isFinite(seconds)) return '—';
  if (seconds < 60) return `${seconds.toFixed(1)}s`;
  const mins = Math.floor(seconds / 60);
  const rem = (seconds % 60).toFixed(0).padStart(2, '0');
  return `${mins}m ${rem}s`;
}

function getStatusDisplay(job: ScrapingJobRecord): {
  label: string;
  badgeClass: string;
  icon: 'running' | 'success' | 'partial' | 'blocked' | 'failed';
} {
  const status = job.monitorStatus ?? job.status.toUpperCase();
  if (job.status === 'running' || status === 'RUNNING') {
    return {
      label: 'RUNNING',
      badgeClass: 'bg-[#6366F1]/15 text-[#6366F1] border-[#6366F1]/30',
      icon: 'running',
    };
  }
  if (status === 'SUCCESS' || job.status === 'completed') {
    return {
      label: 'SUCCESS',
      badgeClass: 'bg-[#10B981]/15 text-[#10B981] border-[#10B981]/30',
      icon: 'success',
    };
  }
  if (status === 'PARTIAL_SUCCESS' || job.status === 'partial_success' || status === 'RATE_LIMITED') {
    return {
      label: status,
      badgeClass: 'bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/30',
      icon: 'partial',
    };
  }
  if (status === 'BLOCKED' || job.status === 'blocked_policy') {
    return {
      label: 'BLOCKED',
      badgeClass: 'bg-[#EF4444]/15 text-[#EF4444] border-[#EF4444]/30',
      icon: 'blocked',
    };
  }
  return {
    label: status === 'ERROR' || job.status === 'failed' || job.status === 'source_unavailable' ? 'FAILED' : status,
    badgeClass: 'bg-[#EF4444]/15 text-[#EF4444] border-[#EF4444]/30',
    icon: 'failed',
  };
}

function getEventBadgeClass(eventType: string): string {
  switch (eventType) {
    case 'job_completed':
      return 'bg-[#10B981]/15 text-[#10B981] border-[#10B981]/30';
    case 'price_changed':
      return 'bg-[#6366F1]/15 text-[#6366F1] border-[#6366F1]/30';
    case 'observation_persisted':
      return 'bg-[#0EA5E9]/15 text-[#0EA5E9] border-[#0EA5E9]/30';
    case 'warning':
      return 'bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/30';
    case 'error':
      return 'bg-[#EF4444]/15 text-[#EF4444] border-[#EF4444]/30';
    default:
      return 'bg-[var(--bg-muted)] text-[var(--text-secondary)] border-[var(--border-subtle)]';
  }
}

function formatEventDetails(ev: ScrapingJobEventRecord): string | null {
  const d = ev.data || {};
  const parts: string[] = [];
  if (typeof d.product === 'string' && d.product) parts.push(d.product);
  if (typeof d.price === 'number') {
    const cur = typeof d.currency === 'string' ? d.currency : '';
    parts.push(`${d.price}${cur ? ` ${cur}` : ''}`);
  }
  if (typeof d.previous_price === 'number' && typeof d.new_price === 'number') {
    const cur = typeof d.currency === 'string' ? d.currency : '';
    parts.push(`${d.previous_price} -> ${d.new_price}${cur ? ` ${cur}` : ''}`);
  }
  if (typeof d.page === 'number') parts.push(`page=${d.page}`);
  if (typeof d.http_status === 'number') parts.push(`HTTP ${d.http_status}`);
  if (typeof d.db_writes_confirmed === 'boolean') {
    parts.push(d.db_writes_confirmed ? 'DB confirmed' : 'DB unconfirmed');
  }
  if (typeof d.error === 'string' && d.error) parts.push(d.error);
  return parts.length > 0 ? parts.join(' · ') : null;
}

export function ScrapingMonitorPanel({
  lang,
  job,
  events,
  connectionState,
  reconnectAttempt,
  streamError,
  elapsedSeconds,
  onReconnect,
}: {
  lang: Language;
  job: ScrapingJobRecord | null;
  events: ScrapingJobEventRecord[];
  connectionState: SSEConnectionState;
  reconnectAttempt: number;
  streamError: string | null;
  elapsedSeconds: number | null;
  onReconnect: () => void;
}) {
  const [logFilter, setLogFilter] = useState<'all' | 'changes' | 'issues'>('all');

  const filteredEvents = useMemo(() => {
    const list =
      logFilter === 'changes'
        ? events.filter((e) => e.event === 'price_changed' || e.event === 'price_detected')
        : logFilter === 'issues'
          ? events.filter((e) => e.event === 'warning' || e.event === 'error')
          : events;
    return [...list].reverse();
  }, [events, logFilter]);

  if (!job) {
    return (
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between gap-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <Activity className="h-4 w-4 text-[#6366F1]" />
              {lang === 'fr'
                ? 'Moniteur Temps Réel des Collectes (SSE)'
                : 'Real-Time Scraping Monitor (SSE)'}
            </CardTitle>
            <span className="font-mono text-[11px] text-[var(--text-muted)]">
              {lang === 'fr' ? 'AUCUNE COLLECTE SÉLECTIONNÉE' : 'NO ACTIVE SELECTION'}
            </span>
          </div>
        </CardHeader>
        <CardContent>
          <p className="text-xs text-[var(--text-secondary)]">
            {lang === 'fr'
              ? 'Cliquez sur « Run Scraping » sur une source autorisée (Jumia, UltraPC ou Books to Scrape) pour suivre en direct les pages visitées, les prix détectés, les écritures base de données et les journaux SSE.'
              : 'Click "Run Scraping" on an authorized source (Jumia, UltraPC, or Books to Scrape) to observe live page visits, detected prices, database writes, and SSE event logs.'}
          </p>
        </CardContent>
      </Card>
    );
  }

  const statusMeta = getStatusDisplay(job);
  const progress = job.progress;
  const isRunning = job.status === 'running';
  const measurablePct =
    progress?.measurable && progress.total && progress.total > 0
      ? Math.min(100, Math.max(0, progress.pct ?? (progress.current / progress.total) * 100))
      : null;

  const counters = [
    {
      key: 'products_examined',
      label: lang === 'fr' ? 'Produits examinés' : 'Products examined',
      value: job.productsExamined ?? job.productsCollected ?? 0,
      accent: 'text-[var(--text-primary)]',
    },
    {
      key: 'prices_detected',
      label: lang === 'fr' ? 'Prix détectés' : 'Prices detected',
      value: job.pricesDetected ?? 0,
      accent: 'text-[var(--text-primary)]',
    },
    {
      key: 'price_changes',
      label: lang === 'fr' ? 'Prix modifiés' : 'Price changes',
      value: job.priceChanges ?? 0,
      accent: 'text-[#6366F1]',
    },
    {
      key: 'prices_unchanged',
      label: lang === 'fr' ? 'Prix inchangés' : 'Prices unchanged',
      value: job.pricesUnchanged ?? 0,
      accent: 'text-[var(--text-secondary)]',
    },
    {
      key: 'rejected_count',
      label: lang === 'fr' ? 'Rejetés' : 'Rejected',
      value: job.rejectedCount ?? 0,
      accent: (job.rejectedCount ?? 0) > 0 ? 'text-[#F59E0B]' : 'text-[var(--text-muted)]',
    },
    {
      key: 'verification_writes',
      label: lang === 'fr' ? 'Écritures DB' : 'Verification writes',
      value: job.verificationWrites ?? 0,
      accent: 'text-[#10B981]',
    },
    {
      key: 'pages_visited',
      label: lang === 'fr' ? 'Pages visitées' : 'Pages visited',
      value: job.pagesVisited ?? 0,
      accent: 'text-[var(--text-primary)]',
    },
  ];

  return (
    <Card data-testid="scraping-monitor-panel">
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <Activity className="h-4 w-4 text-[#6366F1] shrink-0" />
            <CardTitle className="text-base">
              {lang === 'fr' ? 'Moniteur Temps Réel' : 'Real-Time Monitor'}
            </CardTitle>
            <span
              data-testid="monitor-job-id"
              className="font-mono text-xs font-semibold px-2 py-0.5 rounded bg-[var(--bg-app)] border border-[var(--border-subtle)] text-[var(--text-primary)]"
            >
              Job #{job.id}
            </span>
            <span
              data-testid="monitor-job-source"
              className="font-mono text-xs text-[var(--text-secondary)]"
            >
              {job.source}
            </span>
            <span
              data-testid="monitor-job-status"
              className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded border font-mono text-[11px] font-semibold ${statusMeta.badgeClass}`}
            >
              {statusMeta.icon === 'running' && <Loader2 className="h-3 w-3 animate-spin" />}
              {statusMeta.icon === 'success' && <CheckCircle2 className="h-3 w-3" />}
              {statusMeta.icon === 'partial' && <AlertTriangle className="h-3 w-3" />}
              {statusMeta.icon === 'blocked' && <ShieldAlert className="h-3 w-3" />}
              {statusMeta.icon === 'failed' && <XCircle className="h-3 w-3" />}
              {statusMeta.label}
            </span>
          </div>

          <div className="flex items-center gap-2">
            <span
              data-testid="monitor-sse-state"
              className="inline-flex items-center gap-1.5 font-mono text-[11px] text-[var(--text-secondary)]"
            >
              {connectionState === 'connected' && isRunning ? (
                <>
                  <span className="h-2 w-2 rounded-full bg-[#10B981] animate-pulse" />
                  <Radio className="h-3 w-3 text-[#10B981]" />
                  <span className="text-[#10B981]">SSE LIVE</span>
                </>
              ) : connectionState === 'reconnecting' ? (
                <>
                  <RefreshCw className="h-3 w-3 text-[#F59E0B] animate-spin" />
                  <span className="text-[#F59E0B]">
                    {lang === 'fr'
                      ? `RECONNEXION (#${reconnectAttempt})`
                      : `RECONNECTING (#${reconnectAttempt})`}
                  </span>
                </>
              ) : connectionState === 'error' ? (
                <>
                  <WifiOff className="h-3 w-3 text-[#EF4444]" />
                  <span className="text-[#EF4444]">SSE OFFLINE</span>
                </>
              ) : (
                <span className="text-[var(--text-muted)]">
                  {connectionState === 'connecting'
                    ? 'CONNECTING…'
                    : lang === 'fr'
                      ? 'FLUX TERMINÉ'
                      : 'STREAM CLOSED'}
                </span>
              )}
            </span>
            <Button variant="outline" size="sm" onClick={onReconnect}>
              <RefreshCw className="h-3.5 w-3.5" />
              {lang === 'fr' ? 'Synchroniser' : 'Sync'}
            </Button>
          </div>
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        {/* Timing & Current Activity */}
        <div className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] p-3 space-y-2 text-xs">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[var(--text-secondary)]">
            <span className="inline-flex items-center gap-1.5">
              <Clock className="h-3.5 w-3.5 text-[var(--text-muted)]" />
              <span>{lang === 'fr' ? 'Démarré :' : 'Start time:'}</span>
              <span data-testid="monitor-start-time" className="font-mono text-[var(--text-primary)]">
                {formatDateShort(job.startedAt, lang)}
              </span>
            </span>
            <span>·</span>
            <span>
              {lang === 'fr' ? 'Écoulé :' : 'Elapsed:'}{' '}
              <span data-testid="monitor-elapsed" className="font-mono tabular-nums text-[var(--text-primary)]">
                {formatElapsed(elapsedSeconds)}
              </span>
            </span>
            <span>·</span>
            <span>
              {lang === 'fr' ? 'Dernier battement :' : 'Last heartbeat:'}{' '}
              <span data-testid="monitor-heartbeat" className="font-mono text-[var(--text-primary)]">
                {job.heartbeatAt ? formatDateShort(job.heartbeatAt, lang) : '—'}
              </span>
            </span>
          </div>

          <div className="flex flex-wrap items-baseline gap-2 pt-1 border-t border-[var(--border-subtle)]/60">
            <span className="text-[var(--text-muted)] shrink-0">
              {lang === 'fr' ? 'Activité en cours :' : 'Current activity:'}
            </span>
            <span data-testid="monitor-activity" className="font-medium text-[var(--text-primary)]">
              {job.currentActivity ||
                job.errors ||
                (isRunning
                  ? lang === 'fr'
                    ? 'Collecte en cours…'
                    : 'Collection in progress…'
                  : lang === 'fr'
                    ? `Statut final : ${statusMeta.label}`
                    : `Final status: ${statusMeta.label}`)}
            </span>
          </div>
        </div>

        {/* Real Progress Indicator (never invented) */}
        <div className="space-y-1.5">
          <div className="flex items-center justify-between text-xs">
            <span className="text-[var(--text-secondary)]">
              {lang === 'fr' ? 'Progression réelle' : 'Actual progress'}
            </span>
            <span data-testid="monitor-progress-label" className="font-mono tabular-nums text-[var(--text-primary)]">
              {measurablePct !== null && progress
                ? `${progress.current} / ${progress.total} (${measurablePct.toFixed(1)}%)`
                : isRunning
                  ? lang === 'fr'
                    ? 'Indéterminée (total inconnu)'
                    : 'Indeterminate (total unknown)'
                  : lang === 'fr'
                    ? 'Terminée (total préalable non connu)'
                    : 'Completed (total unknown upfront)'}
            </span>
          </div>

          {measurablePct !== null ? (
            <div
              role="progressbar"
              aria-valuenow={Math.round(measurablePct)}
              aria-valuemin={0}
              aria-valuemax={100}
              className="h-2 w-full rounded-full bg-[var(--bg-app)] border border-[var(--border-subtle)] overflow-hidden"
            >
              <div
                className={`h-full transition-all duration-300 ${
                  statusMeta.icon === 'failed' || statusMeta.icon === 'blocked'
                    ? 'bg-[#EF4444]'
                    : statusMeta.icon === 'partial'
                      ? 'bg-[#F59E0B]'
                      : statusMeta.icon === 'success'
                        ? 'bg-[#10B981]'
                        : 'bg-[#6366F1]'
                }`}
                style={{ width: `${measurablePct}%` }}
              />
            </div>
          ) : isRunning ? (
            <div
              role="progressbar"
              aria-label={lang === 'fr' ? 'Progression indéterminée' : 'Indeterminate progress'}
              className="h-2 w-full rounded-full bg-[var(--bg-app)] border border-[var(--border-subtle)] overflow-hidden relative"
            >
              <div className="h-full w-1/3 rounded-full bg-[#6366F1] animate-pulse" />
            </div>
          ) : null}
        </div>

        {streamError && (
          <div className="rounded-lg border border-[#F59E0B]/40 bg-[#F59E0B]/10 px-3 py-2 text-xs text-[#F59E0B]">
            {streamError}
          </div>
        )}

        {job.errors && (
          <div
            data-testid="monitor-job-error"
            className="rounded-lg border border-[#EF4444]/40 bg-[#EF4444]/10 px-3 py-2 text-xs text-[#EF4444]"
          >
            {job.errors}
          </div>
        )}

        {/* 7 Live Counters */}
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5">
          {counters.map((c) => (
            <div
              key={c.key}
              data-testid={`counter-${c.key}`}
              className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] px-3 py-2"
            >
              <div className="text-[11px] text-[var(--text-muted)] truncate" title={c.label}>
                {c.label}
              </div>
              <div className={`text-base font-semibold font-mono tabular-nums mt-0.5 ${c.accent}`}>
                {c.value}
              </div>
            </div>
          ))}
        </div>

        {/* Live Event Log */}
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-semibold text-[var(--text-primary)]">
              {lang === 'fr' ? 'Journal des événements en direct' : 'Live Event Log'} ({events.length})
            </span>
            <div className="flex items-center gap-1.5 text-[11px]">
              {(['all', 'changes', 'issues'] as const).map((f) => (
                <button
                  key={f}
                  type="button"
                  onClick={() => setLogFilter(f)}
                  className={`px-2 py-0.5 rounded border font-mono transition-colors ${
                    logFilter === f
                      ? 'bg-[#6366F1]/15 text-[#6366F1] border-[#6366F1]/40'
                      : 'bg-[var(--bg-app)] text-[var(--text-muted)] border-[var(--border-subtle)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  {f === 'all'
                    ? lang === 'fr'
                      ? 'Tous'
                      : 'All'
                    : f === 'changes'
                      ? lang === 'fr'
                        ? 'Prix'
                        : 'Prices'
                      : lang === 'fr'
                        ? 'Alertes'
                        : 'Issues'}
                </button>
              ))}
            </div>
          </div>

          <div
            data-testid="monitor-event-log"
            className="max-h-64 overflow-y-auto rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] divide-y divide-[var(--border-subtle)]/60"
          >
            {filteredEvents.length === 0 ? (
              <div className="p-3 text-xs text-[var(--text-muted)]">
                {lang === 'fr'
                  ? 'Aucun événement enregistré pour ce filtre.'
                  : 'No events recorded for this filter.'}
              </div>
            ) : (
              filteredEvents.map((ev) => {
                const detail = formatEventDetails(ev);
                return (
                  <div key={ev.seq} className="px-3 py-2 text-xs flex flex-wrap items-start gap-2">
                    <span className="font-mono text-[10px] text-[var(--text-muted)] shrink-0 mt-0.5">
                      #{ev.seq}
                    </span>
                    <span className="font-mono text-[10px] text-[var(--text-muted)] shrink-0 mt-0.5">
                      {ev.timestamp.slice(11, 19)}Z
                    </span>
                    <span
                      className={`px-1.5 py-0.5 rounded border font-mono text-[10px] font-semibold shrink-0 ${getEventBadgeClass(
                        ev.event
                      )}`}
                    >
                      {ev.event}
                    </span>
                    <div className="min-w-0 flex-1">
                      <span className="text-[var(--text-primary)]">{ev.activity}</span>
                      {detail && (
                        <span className="ml-2 font-mono text-[11px] text-[var(--text-muted)]">
                          {detail}
                        </span>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
