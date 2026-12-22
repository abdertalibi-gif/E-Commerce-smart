import { AlertTriangle, Inbox, RefreshCw } from 'lucide-react';
import { Button } from '../ui/button';
import { cn } from '../../lib/utils';

export function LoadingSkeletonGrid({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-4" aria-busy="true" aria-label="Chargement en cours">
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div
            key={i}
            className="h-28 rounded-xl bg-[var(--bg-card)] border border-[var(--border-subtle)] p-5 animate-pulse"
          >
            <div className="h-3 w-24 rounded bg-[var(--bg-muted)] mb-4" />
            <div className="h-7 w-32 rounded bg-[var(--bg-muted)] mb-2" />
            <div className="h-3 w-20 rounded bg-[var(--bg-muted)]" />
          </div>
        ))}
      </div>
      <div className="rounded-xl bg-[var(--bg-card)] border border-[var(--border-subtle)] p-5 space-y-3 animate-pulse">
        {Array.from({ length: rows }).map((_, i) => (
          <div key={i} className="h-10 w-full rounded-lg bg-[var(--bg-muted)]" />
        ))}
      </div>
    </div>
  );
}

export function EmptyStateView({
  title,
  description,
  actionLabel,
  onAction,
  className,
}: {
  title: string;
  description: string;
  actionLabel?: string;
  onAction?: () => void;
  className?: string;
}) {
  return (
    <div
      className={cn(
        'flex flex-col items-center justify-center text-center rounded-xl bg-[var(--bg-card)] border border-[var(--border-subtle)] px-6 py-14',
        className
      )}
    >
      <div className="h-11 w-11 rounded-xl bg-[var(--bg-muted)] flex items-center justify-center text-[var(--text-secondary)] mb-4">
        <Inbox className="h-5 w-5" />
      </div>
      <h3 className="font-display text-base font-semibold text-[var(--text-primary)]">{title}</h3>
      <p className="text-sm text-[var(--text-secondary)] max-w-md mt-1.5">{description}</p>
      {actionLabel && onAction && (
        <Button variant="outline" size="sm" onClick={onAction} className="mt-5">
          {actionLabel}
        </Button>
      )}
    </div>
  );
}

export function ErrorStateView({
  title,
  message,
  retryLabel,
  onRetry,
}: {
  title: string;
  message: string;
  retryLabel: string;
  onRetry: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex flex-col items-center justify-center text-center rounded-xl bg-[var(--bg-card)] border border-[#EF4444]/30 px-6 py-12"
    >
      <div className="h-11 w-11 rounded-xl bg-[#EF4444]/10 flex items-center justify-center text-[#EF4444] mb-4">
        <AlertTriangle className="h-5 w-5" />
      </div>
      <h3 className="font-display text-base font-semibold text-[var(--text-primary)]">{title}</h3>
      <p className="text-sm text-[var(--text-secondary)] max-w-md mt-1.5">{message}</p>
      <Button variant="outline" size="sm" onClick={onRetry} className="mt-5">
        <RefreshCw className="h-3.5 w-3.5" />
        {retryLabel}
      </Button>
    </div>
  );
}
