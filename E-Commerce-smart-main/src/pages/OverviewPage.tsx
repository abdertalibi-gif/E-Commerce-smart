import { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  ArrowDownToLine,
  ArrowUpToLine,
  Layers,
  MessageSquare,
  Package,
  Star,
  TrendingDown,
  Users,
} from 'lucide-react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { Currency, DateRangeOption, Language, PageId, PriceHistoryPoint } from '../types';
import { formatCurrency, formatDateShort } from '../lib/utils';
import { getUiCopy } from '../lib/i18n';
import { useAsyncData } from '../hooks/useAsyncData';
import { useLiveRevision } from '../services/liveSync';
import { intelligenceService } from '../services/intelligenceService';
import { KpiCard } from '../components/dashboard/KpiCard';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/card';
import { Select } from '../components/ui/input';
import { SegmentedTabs } from '../components/ui/controls';
import { PriceEvolutionChart } from '../components/charts/PriceEvolutionChart';
import { MarketCompetitionChart } from '../components/charts/MarketCompetitionChart';
import { CategoryDistributionChart } from '../components/charts/CategoryDistributionChart';
import { SentimentChart } from '../components/charts/SentimentChart';
import { EmptyStateView, ErrorStateView, LoadingSkeletonGrid } from '../components/common/StateViews';
import { LiveStatusBanner } from '../components/common/LiveStatusBanner';

const TREND_COLORS = ['#6366F1', '#06B6D4', '#10B981', '#F59E0B', '#EC4899'];

interface OverviewPageProps {
  currency: Currency;
  dateRange: DateRangeOption;
  lang: Language;
  apiBaseUrl: string;
  onNavigate: (page: PageId) => void;
}

export function OverviewPage({
  currency,
  dateRange,
  lang,
  apiBaseUrl,
  onNavigate,
}: OverviewPageProps) {
  const copy = getUiCopy(lang);
  const liveRevision = useLiveRevision();
  const [selectedProductId, setSelectedProductId] = useState<string>('');
  const [chartWindow, setChartWindow] = useState<'3m' | '6m' | 'all'>('all');
  const [liveProductHistory, setLiveProductHistory] = useState<PriceHistoryPoint[] | null>(null);

  const { data, loading, refreshing, error, reload } = useAsyncData(async () => {
    const [summary, products, comparisons, reviews, marketTrends, mlSentiment, refreshStatus] = await Promise.all([
      intelligenceService.getDashboardSummary(dateRange, apiBaseUrl),
      intelligenceService.getProducts(apiBaseUrl),
      intelligenceService.getComparisons(apiBaseUrl),
      intelligenceService.getReviews(apiBaseUrl),
      intelligenceService.getMarketTrends(apiBaseUrl, dateRange).catch(() => null),
      intelligenceService.getMlSentimentOverview(apiBaseUrl).catch(() => null),
      intelligenceService.getDashboardRefreshStatus(apiBaseUrl).catch(() => null),
    ]);
    return { summary, products, comparisons, reviews, marketTrends, mlSentiment, refreshStatus };
  }, [dateRange, apiBaseUrl]);

  const selectableProducts = useMemo(() => {
    if (!data) return [];
    return [...data.products].sort((a, b) => {
      const da = a.historyDateCount ?? 0;
      const db = b.historyDateCount ?? 0;
      const aHasMulti = da >= 2 ? 1 : 0;
      const bHasMulti = db >= 2 ? 1 : 0;
      if (aHasMulti !== bHasMulti) return bHasMulti - aHasMulti;
      if (db !== da) return db - da;
      return (b.reviewCount ?? 0) - (a.reviewCount ?? 0);
    });
  }, [data]);

  const activeProduct = useMemo(() => {
    if (selectableProducts.length === 0) return null;
    return selectableProducts.find((p) => p.id === selectedProductId) ?? selectableProducts[0];
  }, [selectableProducts, selectedProductId]);

  useEffect(() => {
    if (!activeProduct) {
      setLiveProductHistory(null);
      return;
    }
    let active = true;
    intelligenceService
      .getProductPriceHistory(activeProduct.id, apiBaseUrl)
      .then((hist) => {
        if (active) setLiveProductHistory(hist);
      })
      .catch(() => {
        if (active) setLiveProductHistory(null);
      });
    return () => {
      active = false;
    };
  }, [activeProduct?.id, apiBaseUrl, liveRevision]);

  const filteredHistory = useMemo(() => {
    if (!activeProduct) return [];
    const h = liveProductHistory !== null ? liveProductHistory : activeProduct.priceHistory;
    if (chartWindow === '3m') return h.slice(-3);
    if (chartWindow === '6m') return h.slice(-6);
    return h;
  }, [activeProduct, chartWindow, liveProductHistory]);

  if (loading) return <LoadingSkeletonGrid rows={5} />;
  if (error || !data) {
    return (
      <div className="space-y-4">
        <LiveStatusBanner lang={lang} onNavigate={onNavigate} />
        <ErrorStateView
          title={copy.errorTitle}
          message={error ?? 'Données indisponibles'}
          retryLabel={copy.retry}
          onRetry={reload}
        />
      </div>
    );
  }

  const { summary, products, comparisons, reviews, marketTrends, mlSentiment, refreshStatus } = data;
  const livePrimaryCurrency = summary.primaryCurrency ?? undefined;

  if (products.length === 0) {
    return (
      <div className="space-y-5">
        <LiveStatusBanner
          lang={lang}
          sourceLabel={summary.sourceLabel}
          lastUpdatedAt={summary.lastUpdatedAt}
          onNavigate={onNavigate}
        />
        <EmptyStateView
          title={lang === 'fr' ? 'Aucune donnée réelle disponible' : 'No real data available'}
          description={
            lang === 'fr'
              ? `Dernière collecte : Aucune. Lancez une collecte autorisée depuis Sources de Données.`
              : `Last collection: None. Trigger an authorized collection from Data Sources.`
          }
          actionLabel={lang === 'fr' ? 'Aller vers Sources de Données' : 'Open Data Sources'}
          onAction={() => onNavigate('sources')}
        />
      </div>
    );
  }

  const livePlatformsList =
    summary.platformSummary && summary.platformSummary.length > 0
      ? Array.from(new Set(summary.platformSummary.map((s) => s.platform))).join(' · ')
      : lang === 'fr'
        ? 'Aucune source active'
        : 'No active sources';

  const liveCurrencySummaryText =
    summary.currencyBreakdown && summary.currencyBreakdown.length > 0
      ? summary.currencyBreakdown.map((c) => `${c.products} ${c.currency}`).join(' · ')
      : lang === 'fr'
        ? 'Aucune devise observée'
        : 'No currency observed';

  const trendSeriesKeys =
    marketTrends && marketTrends.series.length > 0
      ? Array.from(
          new Set(marketTrends.series.flatMap((row) => Object.keys(row).filter((k) => k !== 'date')))
        )
      : [];

  return (
    <div className="space-y-6">
      <LiveStatusBanner
        lang={lang}
        sourceLabel={summary.sourceLabel}
        lastUpdatedAt={refreshStatus?.lastCollectionAt ?? summary.lastUpdatedAt}
        nextRunAt={refreshStatus?.nextScheduledRunAt ?? null}
        refreshing={refreshing}
        onNavigate={onNavigate}
      />

      {refreshStatus && (
        <section
          aria-label="État temps réel des collectes"
          className="grid grid-cols-2 sm:grid-cols-4 xl:grid-cols-8 gap-3 rounded-xl bg-[var(--bg-card)] border border-[var(--border-subtle)] p-3.5 text-xs"
        >
          <div>
            <div className="text-[var(--text-muted)]">Sources actives</div>
            <div className="font-mono text-sm font-semibold text-[#10B981] tabular-nums mt-0.5">
              {refreshStatus.activeSourcesCount}
            </div>
          </div>
          <div>
            <div className="text-[var(--text-muted)]">Indisponibles / Bloquées</div>
            <div className="font-mono text-sm font-semibold text-[#EF4444] tabular-nums mt-0.5">
              {refreshStatus.unavailableSourcesCount + refreshStatus.blockedSourcesCount}
            </div>
          </div>
          <div>
            <div className="text-[var(--text-muted)]">Produits vérifiés</div>
            <div className="font-mono text-sm font-semibold text-[var(--text-primary)] tabular-nums mt-0.5">
              {refreshStatus.productsVerifiedCount}
            </div>
          </div>
          <div>
            <div className="text-[var(--text-muted)]">Prix modifiés (cycle)</div>
            <div className="font-mono text-sm font-semibold text-[#6366F1] tabular-nums mt-0.5">
              {refreshStatus.pricesChangedCount}
            </div>
          </div>
          <div>
            <div className="text-[var(--text-muted)]">Prix inchangés</div>
            <div className="font-mono text-sm font-semibold text-[var(--text-secondary)] tabular-nums mt-0.5">
              {refreshStatus.pricesUnchangedCount}
            </div>
          </div>
          <div>
            <div className="text-[var(--text-muted)]">Erreurs collecte</div>
            <div className="font-mono text-sm font-semibold text-[#F59E0B] tabular-nums mt-0.5">
              {refreshStatus.collectionErrorsCount}
            </div>
          </div>
          <div>
            <div className="text-[var(--text-muted)]">Dernier changement prix</div>
            <div className="font-mono text-[11px] font-medium text-[var(--text-primary)] mt-1 truncate">
              {refreshStatus.lastPriceChangeAt ? formatDateShort(refreshStatus.lastPriceChangeAt, lang) : 'Non disponible'}
            </div>
          </div>
          <div>
            <div className="text-[var(--text-muted)]">Observations STALE</div>
            <div className="font-mono text-sm font-semibold text-[var(--text-primary)] tabular-nums mt-0.5">
              {refreshStatus.staleObservationsCount}{' '}
              <span className="text-[10px] text-[var(--text-muted)] font-normal">
                (&gt;{refreshStatus.staleThresholdHours}h)
              </span>
            </div>
          </div>
        </section>
      )}

      {/* 8 KPI Cards */}
      <section aria-label="Indicateurs clés LIVE" className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <KpiCard
          title={lang === 'fr' ? 'Produits analysés' : 'Total Products Analyzed'}
          value={String(summary.totalProducts)}
          icon={Package}
          deltaLabel={liveCurrencySummaryText}
          trend="neutral"
          trendIntent="neutral"
          tooltip={
            lang === 'fr'
              ? 'Nombre réel de fiches produits collectées et validées en base SQL.'
              : 'Actual count of validated product records stored in SQL.'
          }
        />
        <KpiCard
          title={lang === 'fr' ? 'Prix moyen catalogue' : 'Average Product Price'}
          value={
            summary.avgPriceMad !== null
              ? formatCurrency(summary.avgPriceMad, currency, livePrimaryCurrency)
              : 'Non disponible'
          }
          icon={Layers}
          deltaLabel={
            livePrimaryCurrency
              ? `${lang === 'fr' ? 'Devise principale' : 'Primary currency'} : ${livePrimaryCurrency}`
              : lang === 'fr'
                ? 'Aucune observation tarifaire'
                : 'No price observations'
          }
          trend="neutral"
          trendIntent="neutral"
          tooltip={
            lang === 'fr'
              ? 'Moyenne arithmétique calculée uniquement dans la devise principale sans conversion arbitraire.'
              : 'Arithmetic mean computed strictly in the primary currency without arbitrary FX conversion.'
          }
        />
        <KpiCard
          title={lang === 'fr' ? 'Prix le plus bas' : 'Lowest Available Price'}
          value={
            summary.minPriceMad !== null
              ? formatCurrency(summary.minPriceMad, currency, livePrimaryCurrency)
              : 'Non disponible'
          }
          icon={ArrowDownToLine}
          deltaLabel={
            livePrimaryCurrency
              ? `${lang === 'fr' ? 'Plancher vérifié' : 'Verified floor'} (${livePrimaryCurrency})`
              : 'Non disponible'
          }
          trend="neutral"
          trendIntent="neutral"
          tooltip={
            lang === 'fr'
              ? 'Tarif minimum vérifié dans la devise principale.'
              : 'Minimum verified price in the primary currency.'
          }
        />
        <KpiCard
          title={lang === 'fr' ? 'Prix le plus élevé' : 'Highest Available Price'}
          value={
            summary.maxPriceMad !== null
              ? formatCurrency(summary.maxPriceMad, currency, livePrimaryCurrency)
              : 'Non disponible'
          }
          icon={ArrowUpToLine}
          deltaLabel={
            livePrimaryCurrency
              ? `${lang === 'fr' ? 'Plafond vérifié' : 'Verified ceiling'} (${livePrimaryCurrency})`
              : 'Non disponible'
          }
          trend="neutral"
          trendIntent="neutral"
          tooltip={
            lang === 'fr'
              ? 'Tarif maximum vérifié dans la devise principale.'
              : 'Maximum verified price in the primary currency.'
          }
        />
        <KpiCard
          title={lang === 'fr' ? 'Note client moyenne' : 'Average Customer Rating'}
          value={summary.avgRating !== null ? `${summary.avgRating.toFixed(2)} / 5` : 'Non disponible'}
          icon={Star}
          deltaLabel={
            summary.avgRating !== null
              ? `${summary.totalReviews} ${lang === 'fr' ? 'avis réels' : 'real reviews'}`
              : lang === 'fr'
                ? 'Aucun avis noté disponible'
                : 'No rated reviews available'
          }
          trend="neutral"
          trendIntent="neutral"
          tooltip={
            lang === 'fr'
              ? 'Moyenne arithmétique des avis réels collectés en base SQL.'
              : 'Arithmetic average of real customer reviews stored in SQL.'
          }
        />
        <KpiCard
          title={lang === 'fr' ? 'Avis clients analysés' : 'Total Reviews Analyzed'}
          value={new Intl.NumberFormat('fr-FR').format(summary.totalReviews)}
          icon={MessageSquare}
          deltaLabel={
            reviews.length > 0
              ? `${reviews.length} ${lang === 'fr' ? 'extraits textuels vérifiés' : 'verified text reviews'}`
              : lang === 'fr'
                ? 'Aucun extrait textuel collecté'
                : 'No review texts collected'
          }
          trend="neutral"
          trendIntent="neutral"
          tooltip={
            lang === 'fr'
              ? 'Nombre exact d’avis clients réels enregistrés dans la table reviews.'
              : 'Exact count of real customer reviews stored in the reviews table.'
          }
        />
        <KpiCard
          title={lang === 'fr' ? 'Concurrents surveillés' : 'Competitors Monitored'}
          value={String(summary.competitorsMonitored)}
          icon={Users}
          deltaLabel={livePlatformsList}
          trend="neutral"
          trendIntent="neutral"
          tooltip={
            lang === 'fr'
              ? 'Vendeurs réels issus des sources collectées.'
              : 'Real sellers from collected data sources.'
          }
        />
        <KpiCard
          title={lang === 'fr' ? 'Variations de prix' : 'Price Changes Detected'}
          value={String(summary.priceChangesDetected)}
          icon={TrendingDown}
          deltaLabel={lang === 'fr' ? 'Historique SQL même devise' : 'Same-currency SQL history'}
          trend="neutral"
          trendIntent="neutral"
          tooltip={
            lang === 'fr'
              ? 'Nombre réel de variations tarifaires observées sur des relevés successifs de même devise.'
              : 'Real count of price shifts observed across successive same-currency snapshots.'
          }
        />
      </section>

      {/* Primary Charts Row: A (Price Evolution) + B (Market Competition) */}
      <section className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <CardTitle>
                  {lang === 'fr' ? 'Évolution des Prix par Vendeur' : 'Price Evolution by Seller'}
                </CardTitle>
                <CardDescription>
                  {lang === 'fr'
                    ? 'Historique des observations réelles (LIVE)'
                    : 'Observed price timeline (LIVE)'}
                </CardDescription>
              </div>
              <SegmentedTabs
                value={chartWindow}
                onChange={setChartWindow}
                options={[
                  { value: '3m', label: '3M' },
                  { value: '6m', label: '6M' },
                  { value: 'all', label: lang === 'fr' ? 'Tout' : 'All' },
                ]}
              />
            </div>
            <div className="pt-2">
              <Select
                aria-label="Sélectionner un produit"
                value={activeProduct?.id ?? ''}
                onChange={(e) => setSelectedProductId(e.target.value)}
                className="w-full sm:w-80 text-xs"
              >
                {selectableProducts.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.platform} · {p.currency ?? 'Devise non précisée'})
                  </option>
                ))}
              </Select>
            </div>
          </CardHeader>
          <CardContent>
            <PriceEvolutionChart
              data={filteredHistory}
              currency={currency}
              sourceCurrency={activeProduct?.currency}
            />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <CardTitle>
                  {lang === 'fr'
                    ? 'Compétition Marché entre Plateformes'
                    : 'Cross-Platform Price Competition'}
                </CardTitle>
                <CardDescription>
                  {lang === 'fr'
                    ? 'Comparaison à référence et devise équivalentes (LIVE)'
                    : 'Matched-SKU & single-currency comparison (LIVE)'}
                </CardDescription>
              </div>
              <button
                type="button"
                onClick={() => onNavigate('comparison')}
                className="text-xs font-medium text-[#6366F1] hover:underline cursor-pointer whitespace-nowrap"
              >
                {lang === 'fr' ? 'Comparer en détail →' : 'Detailed comparison →'}
              </button>
            </div>
          </CardHeader>
          <CardContent>
            <MarketCompetitionChart
              comparisons={comparisons}
              currency={currency}
              sourceCurrency={livePrimaryCurrency}
              lang={lang}
              onOpenSources={() => onNavigate('sources')}
            />
            {comparisons.length > 0 && (
              <div className="mt-3 pt-3 border-t border-[var(--border-subtle)] flex flex-wrap gap-x-5 gap-y-1.5 text-xs text-[var(--text-secondary)]">
                {comparisons.slice(0, 3).map((c) => (
                  <div key={c.id} className="flex items-center gap-1.5">
                    <span className="font-medium text-[var(--text-primary)]">{c.brand}:</span>
                    <span className="text-[#10B981] font-medium">{c.cheapestPlatform}</span>
                    <span className="font-mono tabular-nums text-[var(--text-muted)]">
                      (
                      {c.minPrice !== null
                        ? formatCurrency(c.minPrice, currency, c.currency)
                        : 'Non disponible'}
                      )
                    </span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </section>

      {/* Secondary Charts Row: C (Categories) + D (Customer Sentiment) + E (Market Trends) */}
      <section className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>
              {lang === 'fr' ? 'Répartition par Catégorie' : 'Category Distribution'}
            </CardTitle>
            <CardDescription>
              {lang === 'fr' ? 'Structure du catalogue vérifié (LIVE)' : 'Verified catalog breakdown (LIVE)'}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <CategoryDistributionChart products={products} />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <div>
                <CardTitle>
                  {lang === 'fr' ? 'Sentiment Clients (LIVE)' : 'Customer Sentiment (LIVE)'}
                </CardTitle>
                <CardDescription>
                  {mlSentiment?.model_status === 'ready'
                    ? 'TF-IDF + Logistic Regression (LIVE)'
                    : `Statut NLP : ${mlSentiment?.model_status ?? 'not_trained'}`}
                </CardDescription>
              </div>
              <button
                type="button"
                onClick={() => onNavigate('sentiment')}
                className="text-xs font-medium text-[#6366F1] hover:underline cursor-pointer"
              >
                {lang === 'fr' ? 'Explorer' : 'Explore'}
              </button>
            </div>
          </CardHeader>
          <CardContent>
            {mlSentiment?.model_status === 'ready' ? (
              <SentimentChart
                counts={{
                  positive: mlSentiment.positive,
                  neutral: mlSentiment.neutral,
                  negative: mlSentiment.negative,
                }}
                lang={lang}
              />
            ) : (
              <div className="h-[270px] flex flex-col items-center justify-center text-center px-4 text-xs text-[var(--text-secondary)] space-y-2">
                <div className="font-mono font-semibold text-[#F59E0B]">
                  {mlSentiment?.model_status ?? 'not_trained'}
                </div>
                <p>
                  {mlSentiment?.message ??
                    (lang === 'fr'
                      ? 'Aucune donnée sentiment NLP entraînée disponible pour le moment.'
                      : 'No trained NLP sentiment predictions available yet.')}
                </p>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <div>
                <CardTitle>
                  {lang === 'fr' ? 'Tendances Prix Moyens' : 'Average Price Trends'}
                </CardTitle>
                <CardDescription>
                  {lang === 'fr'
                    ? `Séries SQL (${marketTrends?.primary_currency ?? livePrimaryCurrency ?? '—'})`
                    : `SQL series (${marketTrends?.primary_currency ?? livePrimaryCurrency ?? '—'})`}
                </CardDescription>
              </div>
              <Activity className="h-4 w-4 text-[#06B6D4]" />
            </div>
          </CardHeader>
          <CardContent>
            {marketTrends && marketTrends.series.length >= 2 && trendSeriesKeys.length > 0 ? (
              <div className="w-full h-[270px]">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={marketTrends.series} margin={{ top: 10, right: 12, left: 0, bottom: 4 }}>
                    <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" vertical={false} />
                    <XAxis
                      dataKey="date"
                      stroke="var(--chart-axis)"
                      tick={{ fill: 'var(--chart-axis)', fontSize: 11 }}
                    />
                    <YAxis
                      stroke="var(--chart-axis)"
                      tick={{ fill: 'var(--chart-axis)', fontSize: 11 }}
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: 'var(--chart-tooltip-bg)',
                        borderColor: 'var(--border-subtle)',
                        borderRadius: '0.75rem',
                        fontSize: '12px',
                        color: 'var(--text-primary)',
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: '11px' }} />
                    {trendSeriesKeys.map((catKey, idx) => (
                      <Line
                        key={catKey}
                        type="monotone"
                        dataKey={catKey}
                        stroke={TREND_COLORS[idx % TREND_COLORS.length]}
                        strokeWidth={2}
                        dot={{ r: 2.5 }}
                      />
                    ))}
                  </LineChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="h-[270px] flex flex-col items-center justify-center text-center px-4 text-xs text-[var(--text-secondary)] space-y-2">
                <div className="font-mono font-semibold text-[#F59E0B]">insufficient_data</div>
                <p>
                  {lang === 'fr'
                    ? `Historique temporel insuffisant (${marketTrends?.series.length ?? 0} date(s) collectée(s)) pour tracer une évolution multi-jours.`
                    : `Insufficient historical snapshots (${marketTrends?.series.length ?? 0} date(s)) to plot a multi-day trend.`}
                </p>
              </div>
            )}
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
