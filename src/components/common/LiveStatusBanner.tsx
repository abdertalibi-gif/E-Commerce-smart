import { Database, Radio } from 'lucide-react';
import type { Language, PageId } from '../../types';
import { formatDateShort } from '../../lib/utils';

interface LiveStatusBannerProps {
  lang: Language;
  sourceLabel?: string;
  lastUpdatedAt?: string | null;
  onNavigate?: (page: PageId) => void;
}

export function LiveStatusBanner({
  lang,
  sourceLabel,
  lastUpdatedAt,
  onNavigate,
}: LiveStatusBannerProps) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-[var(--bg-card)] border border-[var(--border-subtle)] px-4 py-2.5 text-xs">
      <div className="flex flex-wrap items-center gap-2 text-[var(--text-secondary)]">
        <Radio className="h-4 w-4 text-[#10B981] shrink-0" />
        <span>
          <strong className="font-semibold text-[var(--text-primary)]">LIVE</strong>
          <span className="mx-1.5" aria-hidden="true">·</span>
          <span>
            {sourceLabel ??
              (lang === 'fr'
                ? 'Données réelles vérifiées · Neon PostgreSQL (/api/v1)'
                : 'Verified real data · Neon PostgreSQL (/api/v1)')}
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
