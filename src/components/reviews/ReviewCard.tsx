import { ExternalLink, ShieldCheck, Star } from 'lucide-react';
import type { CustomerReview, Language } from '../../types';
import { formatDateShort, safeExternalUrl } from '../../lib/utils';

export function ReviewCard({
  review,
  lang,
  nlpReady = false,
}: {
  review: CustomerReview;
  lang: Language;
  nlpReady?: boolean;
}) {
  const showSentiment = nlpReady && Boolean(review.sentimentLabel);
  const sentimentText =
    review.sentimentLabel === 'positive'
      ? `${lang === 'fr' ? 'Positif' : 'Positive'} (NLP)`
      : review.sentimentLabel === 'negative'
        ? `${lang === 'fr' ? 'Négatif' : 'Negative'} (NLP)`
        : `${lang === 'fr' ? 'Neutre' : 'Neutral'} (NLP)`;

  const sentimentColor =
    review.sentimentLabel === 'positive'
      ? 'text-[#10B981]'
      : review.sentimentLabel === 'negative'
        ? 'text-[#EF4444]'
        : 'text-[#F59E0B]';

  const verifiedUrl = safeExternalUrl(review.sourceUrl);

  return (
    <article className="rounded-xl bg-[var(--bg-card)] border border-[var(--border-subtle)] p-5 flex flex-col justify-between gap-3">
      <div>
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--text-secondary)]">
          <div className="flex items-center gap-2 min-w-0">
            <span className="font-semibold text-[var(--text-primary)]">{review.platform}</span>
            <span aria-hidden="true">·</span>
            <span className="truncate">{review.sourceLabel}</span>
            <span aria-hidden="true">·</span>
            <span className="font-mono tabular-nums">{formatDateShort(review.date, lang)}</span>
          </div>
          <div className="flex items-center gap-1 font-mono font-semibold text-[var(--text-primary)] tabular-nums shrink-0">
            <Star className="h-3.5 w-3.5 text-[#F59E0B] fill-[#F59E0B]" />
            <span>{review.rating}/5</span>
          </div>
        </div>

        <h4 className="font-display text-sm font-semibold text-[var(--text-primary)] mt-2.5">
          {review.title}
        </h4>
        <p className="text-sm text-[var(--text-secondary)] mt-1.5 leading-relaxed">{review.text}</p>
      </div>

      <div className="pt-3 border-t border-[var(--border-subtle)] flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="text-[var(--text-muted)] truncate max-w-md flex items-center gap-1.5">
          <span className="text-[var(--text-secondary)] font-medium truncate">{review.productName}</span>
          <span aria-hidden="true">·</span>
          <span>{review.author}</span>
          {verifiedUrl && (
            <a
              href={verifiedUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-[#6366F1] hover:underline shrink-0"
              title={verifiedUrl}
            >
              <ExternalLink className="h-3 w-3" />
            </a>
          )}
        </div>
        {showSentiment ? (
          <span className={`font-medium shrink-0 ${sentimentColor}`}>{sentimentText}</span>
        ) : (
          <span className="inline-flex items-center gap-1 font-mono text-[11px] text-[#10B981] shrink-0">
            <ShieldCheck className="h-3.5 w-3.5" />
            {review.verificationStatus ?? 'verified'}
          </span>
        )}
      </div>
    </article>
  );
}
