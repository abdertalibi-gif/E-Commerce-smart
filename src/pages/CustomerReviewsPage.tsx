import { useMemo, useState } from 'react';
import { Search } from 'lucide-react';
import type { Language } from '../types';
import { getUiCopy } from '../lib/i18n';
import { useAsyncData } from '../hooks/useAsyncData';
import { intelligenceService } from '../services/intelligenceService';
import { Input, Select } from '../components/ui/input';
import { Button } from '../components/ui/button';
import { ReviewCard } from '../components/reviews/ReviewCard';
import { LiveStatusBanner } from '../components/common/LiveStatusBanner';
import { EmptyStateView, ErrorStateView, LoadingSkeletonGrid } from '../components/common/StateViews';

const REVIEWS_PER_PAGE = 6;

export function CustomerReviewsPage({
  lang,
  globalSearch,
  apiBaseUrl,
}: {
  lang: Language;
  globalSearch: string;
  apiBaseUrl: string;
}) {
  const copy = getUiCopy(lang);
  const { data: reviews, loading, error, reload } = useAsyncData(
    () => intelligenceService.getReviews(apiBaseUrl),
    [apiBaseUrl]
  );

  const mlSentimentQuery = useAsyncData(
    () => intelligenceService.getMlSentimentOverview(apiBaseUrl).catch(() => null),
    [apiBaseUrl]
  );

  const [textQuery, setTextQuery] = useState('');
  const [ratingFilter, setRatingFilter] = useState<string>('all');
  const [sentimentFilter, setSentimentFilter] = useState<string>('all');
  const [productFilter, setProductFilter] = useState<string>('all');
  const [platformFilter, setPlatformFilter] = useState<string>('all');
  const [page, setPage] = useState(1);

  const effectiveQuery = (textQuery || globalSearch).trim().toLowerCase();
  const nlpReady = Boolean(mlSentimentQuery.data?.model_status === 'ready');

  const productNames = useMemo(() => {
    if (!reviews) return [];
    return Array.from(new Set(reviews.map((r) => r.productName)));
  }, [reviews]);

  const platforms = useMemo(() => {
    if (!reviews) return [];
    return Array.from(new Set(reviews.map((r) => r.platform)));
  }, [reviews]);

  const filtered = useMemo(() => {
    if (!reviews) return [];
    return reviews.filter((r) => {
      const matchText =
        !effectiveQuery ||
        r.text.toLowerCase().includes(effectiveQuery) ||
        r.title.toLowerCase().includes(effectiveQuery) ||
        r.productName.toLowerCase().includes(effectiveQuery);
      const matchRating =
        ratingFilter === 'all'
          ? true
          : ratingFilter === 'low'
            ? r.rating <= 2
            : r.rating === Number(ratingFilter);
      const matchSentiment =
        !nlpReady ||
        sentimentFilter === 'all' ||
        r.sentimentLabel === sentimentFilter;
      const matchProd = productFilter === 'all' || r.productName === productFilter;
      const matchPlat = platformFilter === 'all' || r.platform === platformFilter;
      return matchText && matchRating && matchSentiment && matchProd && matchPlat;
    });
  }, [reviews, effectiveQuery, ratingFilter, sentimentFilter, productFilter, platformFilter, nlpReady]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / REVIEWS_PER_PAGE));
  const safePage = Math.min(page, totalPages);
  const paginated = filtered.slice(
    (safePage - 1) * REVIEWS_PER_PAGE,
    safePage * REVIEWS_PER_PAGE
  );

  const resetAll = () => {
    setTextQuery('');
    setRatingFilter('all');
    setSentimentFilter('all');
    setProductFilter('all');
    setPlatformFilter('all');
    setPage(1);
  };

  if (loading) return <LoadingSkeletonGrid rows={4} />;
  if (error || !reviews) {
    return (
      <div className="space-y-4">
        <LiveStatusBanner lang={lang} />
        <ErrorStateView
          title={copy.errorTitle}
          message={error ?? 'Erreur'}
          retryLabel={copy.retry}
          onRetry={reload}
        />
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <LiveStatusBanner lang={lang} lastUpdatedAt={reviews[0]?.date ?? null} />

      <div className="rounded-xl bg-[var(--bg-card)] border border-[var(--border-subtle)] p-4 flex flex-wrap items-center gap-3">
        <div className="relative w-full sm:w-64">
          <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-[var(--text-muted)]" />
          <Input
            value={textQuery}
            onChange={(e) => {
              setTextQuery(e.target.value);
              setPage(1);
            }}
            placeholder={lang === 'fr' ? 'Rechercher dans les avis…' : 'Search review text…'}
            className="pl-9"
          />
        </div>

        <Select
          aria-label="Filtrer par note"
          value={ratingFilter}
          onChange={(e) => {
            setRatingFilter(e.target.value);
            setPage(1);
          }}
        >
          <option value="all">{lang === 'fr' ? 'Toutes notes' : 'All ratings'}</option>
          <option value="5">5 / 5</option>
          <option value="4">4 / 5</option>
          <option value="3">3 / 5</option>
          <option value="low">{lang === 'fr' ? '≤ 2 / 5' : '≤ 2 / 5'}</option>
        </Select>

        <Select
          aria-label="Filtrer par sentiment"
          value={!nlpReady ? 'all' : sentimentFilter}
          disabled={!nlpReady}
          onChange={(e) => {
            setSentimentFilter(e.target.value);
            setPage(1);
          }}
        >
          <option value="all">
            {!nlpReady
              ? lang === 'fr'
                ? 'Sentiment (NLP non prêt)'
                : 'Sentiment (NLP not ready)'
              : lang === 'fr'
                ? 'Tous sentiments'
                : 'All sentiments'}
          </option>
          <option value="positive">{lang === 'fr' ? 'Positif' : 'Positive'}</option>
          <option value="neutral">{lang === 'fr' ? 'Neutre' : 'Neutral'}</option>
          <option value="negative">{lang === 'fr' ? 'Négatif' : 'Negative'}</option>
        </Select>

        <Select
          aria-label="Filtrer par produit"
          value={productFilter}
          onChange={(e) => {
            setProductFilter(e.target.value);
            setPage(1);
          }}
          className="max-w-[240px]"
        >
          <option value="all">{lang === 'fr' ? 'Tous produits' : 'All products'}</option>
          {productNames.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </Select>

        <Select
          aria-label="Filtrer par plateforme"
          value={platformFilter}
          onChange={(e) => {
            setPlatformFilter(e.target.value);
            setPage(1);
          }}
        >
          <option value="all">{lang === 'fr' ? 'Toutes plateformes' : 'All platforms'}</option>
          {platforms.map((plat) => (
            <option key={plat} value={plat}>
              {plat}
            </option>
          ))}
        </Select>

        {(textQuery ||
          ratingFilter !== 'all' ||
          sentimentFilter !== 'all' ||
          productFilter !== 'all' ||
          platformFilter !== 'all') && (
          <Button variant="ghost" size="sm" onClick={resetAll}>
            {copy.resetFilters}
          </Button>
        )}
      </div>

      <div className="text-xs text-[var(--text-secondary)] tabular-nums flex flex-wrap items-center justify-between gap-2">
        <span>
          {filtered.length}{' '}
          {lang === 'fr' ? 'avis clients réels affichés (LIVE)' : 'real customer reviews shown (LIVE)'}
        </span>
        {mlSentimentQuery.data && (
          <span className="font-mono text-[11px] text-[var(--text-muted)]">
            NLP status: {mlSentimentQuery.data.model_status}
          </span>
        )}
      </div>

      {reviews.length === 0 ? (
        <EmptyStateView
          title={lang === 'fr' ? 'Aucune donnée réelle disponible' : 'No real data available'}
          description={
            lang === 'fr'
              ? 'Source : /api/v1/reviews · Aucun avis client réel collecté pour le moment.'
              : 'Source: /api/v1/reviews · No real customer reviews collected yet.'
          }
          actionLabel={copy.retry}
          onAction={reload}
        />
      ) : filtered.length === 0 ? (
        <EmptyStateView
          title={copy.emptyTitle}
          description={copy.emptyDesc}
          actionLabel={copy.resetFilters}
          onAction={resetAll}
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {paginated.map((rev) => (
            <ReviewCard
              key={rev.id}
              review={rev}
              lang={lang}
              nlpReady={nlpReady}
            />
          ))}
        </div>
      )}

      {totalPages > 1 && (
        <div className="flex items-center justify-between pt-2">
          <span className="text-xs text-[var(--text-muted)] tabular-nums">
            Page {safePage} / {totalPages}
          </span>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={safePage <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              {lang === 'fr' ? 'Précédent' : 'Previous'}
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={safePage >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            >
              {lang === 'fr' ? 'Suivant' : 'Next'}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
