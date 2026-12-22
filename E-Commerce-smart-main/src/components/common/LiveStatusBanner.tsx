import { AlertCircle, Clock, Database, Radio, RefreshCw } from 'lucide-react';
import type { Language, PageId } from '../../types';
import { formatDateShort } from '../../lib/utils';
import { useLiveSyncState } from '../../services/liveSync';

interface LiveStatusBannerProps {
  lang: Language;
  sourceLabel?: string;
  lastUpdatedAt?: string | null;
  nextRunAt?: string | null;
  refreshing?: boolean;
  onNavigate?: (page: PageId) => void;
}

export function LiveStatusBanner({
  lang,
  sourceLabel,
  lastUpdatedAt,
  nextRunAt,
  refreshing,
  onNavigate,
}: LiveStatusBannerProps) {
  const live = useLiveSyncState();
  const pollSec = Math.round((live.pollIntervalMs || 30000) / 1000);

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-[var(--bg-card)] border border-[var(--border-subtle)] px-4 py-2.5 text-xs">
      <div className="flex flex-wrap items-center gap-2 text-[var(--text-secondary)]">
        {live.online ? (
          <Radio className="h-4 w-4 text-[#10B981] shrink-0" />
        ) : (
          <AlertCircle className="h-4 w-4 text-[#EF4444] shrink-0" />
        )}
        <span>
          <strong className="font-semibold text-[var(--text-primary)]">
            {live.online ? 'LIVE' : 'HORS LIGNE'}
          </strong>
          <span className="mx-1.5" aria-hidden="true">·</span>
          <span>
            {sourceLabel ??
              (lang === 'fr'
                ? 'Données issues de l’API LIVE'
                : 'Data from the LIVE API')}
          </span>
          <span className="mx-1.5" aria-hidden="true">·</span>
          <span className="font-mono text-[var(--text-muted)]">
            {lang === 'fr' ? 'Dernière collecte :' : 'Last collection:'}{' '}
            {lastUpdatedAt
              ? formatDateShort(lastUpdatedAt, lang)
              : lang === 'fr'
                ? 'Aucune collecte'
                : 'No collection yet'}
          </span>
          {live.lastSyncAt && (
            <>
              <span className="mx-1.5" aria-hidden="true">·</span>
              <span className="font-mono text-[var(--text-muted)]">
                {lang === 'fr' ? `Synchro UI (${pollSec}s) :` : `UI sync (${pollSec}s):`}{' '}
                {formatDateShort(live.lastSyncAt, lang)}
              </span>
            </>
          )}
          {nextRunAt && (
            <>
              <span className="mx-1.5" aria-hidden="true">·</span>
              <span className="inline-flex items-center gap-1 font-mono text-[var(--text-muted)]">
                <Clock className="h-3 w-3 shrink-0" />
                {lang === 'fr' ? 'Prochain contrôle :' : 'Next check:'}{' '}
                {formatDateShort(nextRunAt, lang)}
              </span>
            </>
          )}
          {(refreshing || live.syncing) && (
            <span className="ml-2 inline-flex items-center gap-1 text-[#6366F1] font-mono">
              <RefreshCw className="h-3 w-3 animate-spin" />
              {lang === 'fr' ? 'Actualisation…' : 'Refreshing…'}
            </span>
          )}
          {!live.online && live.error && (
            <span className="ml-2 font-mono text-[#EF4444]">
              ({live.error})
            </span>
          )}
        </span>
      </div>

      {onNavigate && (
        <div className="flex items-center gap-3 shrink-0">
          <button
            type="button"
            onClick={() => onNavigate('sources')}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition-colors whitespace-nowrap cursor-pointer"
          >
            <Database className="h-3.5 w-3.5" />
            {lang === 'fr' ? 'Sources' : 'Sources'}
          </button>
        </div>
      )}
    </div>
  );
}
