import type { LucideIcon } from 'lucide-react';
import { ArrowDownRight, ArrowUpRight, HelpCircle, Minus } from 'lucide-react';
import { InfoTooltip } from '../ui/dialog';
import { cn } from '../../lib/utils';

export interface KpiCardProps {
  title: string;
  value: string;
  icon: LucideIcon;
  deltaLabel?: string;
  trend?: 'up' | 'down' | 'neutral';
  trendIntent?: 'positive' | 'negative' | 'neutral';
  tooltip: string;
}

export function KpiCard({
  title,
  value,
  icon: Icon,
  deltaLabel,
  trend = 'neutral',
  trendIntent = 'neutral',
  tooltip,
}: KpiCardProps) {
  const TrendIcon =
    trend === 'up' ? ArrowUpRight : trend === 'down' ? ArrowDownRight : Minus;

  const trendColor =
    trendIntent === 'positive'
      ? 'text-[#10B981]'
      : trendIntent === 'negative'
        ? 'text-[#EF4444]'
        : 'text-[var(--text-secondary)]';

  return (
    <div className="rounded-xl bg-[var(--bg-card)] border border-[var(--border-subtle)] p-5 flex flex-col justify-between gap-3 transition-colors duration-150 hover:border-[var(--border-strong)]">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-1.5 min-w-0">
          <span className="text-xs font-medium text-[var(--text-secondary)] truncate">
            {title}
          </span>
          <InfoTooltip content={tooltip}>
            <button
              type="button"
              aria-label={`Information sur ${title}`}
              className="text-[var(--text-muted)] hover:text-[var(--text-primary)] transition-colors cursor-help focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#6366F1] rounded"
            >
              <HelpCircle className="h-3.5 w-3.5" />
            </button>
          </InfoTooltip>
        </div>
        <div className="h-8 w-8 rounded-lg bg-[#6366F1]/10 text-[#6366F1] flex items-center justify-center shrink-0">
          <Icon className="h-4 w-4" />
        </div>
      </div>

      <div>
        <div className="font-mono text-2xl font-semibold tracking-tight text-[var(--text-primary)] tabular-nums">
          {value}
        </div>
        <div className="mt-1.5 flex items-center justify-between gap-2 text-xs">
          {deltaLabel ? (
            <span className={cn('inline-flex items-center gap-1 font-medium tabular-nums', trendColor)}>
              <TrendIcon className="h-3.5 w-3.5" />
              <span>{deltaLabel}</span>
            </span>
          ) : (
            <span className="text-[var(--text-muted)]">—</span>
          )}
        </div>
      </div>
    </div>
  );
}
