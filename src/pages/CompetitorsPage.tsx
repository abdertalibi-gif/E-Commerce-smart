import { useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ExternalLink, Star } from 'lucide-react';
import type { Currency, Language } from '../types';
import { formatCurrency, formatPercent, safeExternalUrl } from '../lib/utils';
import { getUiCopy } from '../lib/i18n';
import { useAsyncData } from '../hooks/useAsyncData';
import { intelligenceService } from '../services/intelligenceService';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/card';
import { Select } from '../components/ui/input';
import { LiveStatusBanner } from '../components/common/LiveStatusBanner';
import { EmptyStateView, ErrorStateView, LoadingSkeletonGrid } from '../components/common/StateViews';

export function CompetitorsPage({
  currency,
  lang,
  apiBaseUrl,
}: {
  currency: Currency;
  lang: Language;
  apiBaseUrl: string;
}) {
  const copy = getUiCopy(lang);
  const { data: competitors, loading, error, reload } = useAsyncData(
    () => intelligenceService.getCompetitors(apiBaseUrl),
    [apiBaseUrl]
  );
  const [platformFilter, setPlatformFilter] = useState<string>('all');

  const platforms = useMemo(() => {
    if (!competitors) return [];
    return Array.from(new Set(competitors.map((c) => c.platform)));
  }, [competitors]);

  const filtered = useMemo(() => {
    if (!competitors) return [];
    return competitors.filter((c) => platformFilter === 'all' || c.platform === platformFilter);
  }, [competitors, platformFilter]);

  if (loading) return <LoadingSkeletonGrid rows={5} />;
  if (error || !competitors) {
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

  if (competitors.length === 0) {
    return (
      <div className="space-y-5">
        <LiveStatusBanner lang={lang} />
        <EmptyStateView
          title={lang === 'fr' ? 'Aucune donnée réelle disponible' : 'No real data available'}
          description={
            lang === 'fr'
              ? 'Aucun vendeur concurrent enregistré en base LIVE.'
              : 'No competitor sellers stored in LIVE database yet.'
          }
          actionLabel={copy.retry}
          onAction={reload}
        />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <LiveStatusBanner lang={lang} />

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="text-xs text-[var(--text-secondary)]">
          {lang === 'fr'
            ? 'Indice 100 = Prix moyen du marché dans la même devise (LIVE)'
            : 'Index 100 = Same-currency market average price (LIVE)'}
        </div>
        <Select
          aria-label="Filtrer par plateforme"
          value={platformFilter}
          onChange={(e) => setPlatformFilter(e.target.value)}
        >
          <option value="all">{lang === 'fr' ? 'Toutes plateformes' : 'All platforms'}</option>
          {platforms.map((plat) => (
            <option key={plat} value={plat}>
              {plat}
            </option>
          ))}
        </Select>
      </div>

      {/* Charts Row: Price Positioning Index + Rating Comparison */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>
              {lang === 'fr'
                ? 'Positionnement Prix par Vendeur (Indice Marché)'
                : 'Seller Price Positioning (Market Index)'}
            </CardTitle>
            <CardDescription>
              {lang === 'fr'
                ? 'Un indice < 100 indique un positionnement plus agressif que la moyenne (LIVE)'
                : 'An index < 100 indicates more aggressive pricing than market average (LIVE)'}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={filtered.filter((c) => c.priceIndexVsMarket !== null)} margin={{ top: 10, right: 16, left: 0, bottom: 20 }}>
                  <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" vertical={false} />
                  <XAxis
                    dataKey="sellerName"
                    stroke="var(--chart-axis)"
                    tick={{ fill: 'var(--chart-axis)', fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                    tickFormatter={(v: string) => v.split(' ')[0]}
                  />
                  <YAxis
                    domain={[80, 115]}
                    stroke="var(--chart-axis)"
                    tick={{ fill: 'var(--chart-axis)', fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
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
                  <Legend wrapperStyle={{ fontSize: '12px' }} />
                  <Bar
                    dataKey="priceIndexVsMarket"
                    name={lang === 'fr' ? 'Indice Prix (Base 100)' : 'Price Index (Base 100)'}
                    fill="#6366F1"
                    radius={[4, 4, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>
              {lang === 'fr'
                ? 'Notes Moyennes & Fiabilité Stock'
                : 'Average Ratings & Stock Reliability'}
            </CardTitle>
            <CardDescription>
              {lang === 'fr'
                ? 'Comparaison qualitative des vendeurs suivis (LIVE)'
                : 'Qualitative benchmark across monitored sellers (LIVE)'}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={filtered.filter((c) => c.priceIndexVsMarket !== null)} margin={{ top: 10, right: 16, left: 0, bottom: 20 }}>
                  <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" vertical={false} />
                  <XAxis
                    dataKey="sellerName"
                    stroke="var(--chart-axis)"
                    tick={{ fill: 'var(--chart-axis)', fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                    tickFormatter={(v: string) => v.split(' ')[0]}
                  />
                  <YAxis
                    domain={[0, 100]}
                    stroke="var(--chart-axis)"
                    tick={{ fill: 'var(--chart-axis)', fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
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
                  <Legend wrapperStyle={{ fontSize: '12px' }} />
                  <Bar
                    dataKey="stockReliabilityPct"
                    name={lang === 'fr' ? 'Disponibilité (%)' : 'Stock Availability (%)'}
                    fill="#06B6D4"
                    radius={[4, 4, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Comparative Table */}
      <Card>
        <CardHeader>
          <CardTitle>
            {lang === 'fr'
              ? 'Tableau Comparatif Concurrentiel (LIVE)'
              : 'Competitor Benchmark Matrix (LIVE)'}
          </CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="border-y border-[var(--border-subtle)] text-xs text-[var(--text-secondary)]">
                  <th className="py-3 px-4 font-medium">{lang === 'fr' ? 'Vendeur' : 'Seller'}</th>
                  <th className="py-3 px-4 font-medium">
                    {lang === 'fr' ? 'Plateforme' : 'Platform'}
                  </th>
                  <th className="py-3 px-4 font-medium text-right">
                    {lang === 'fr' ? 'Produits' : 'SKUs'}
                  </th>
                  <th className="py-3 px-4 font-medium text-right">
                    {lang === 'fr' ? 'Prix moyen' : 'Avg price'}
                  </th>
                  <th className="py-3 px-4 font-medium text-right">
                    {lang === 'fr' ? 'Écart marché' : 'Market gap'}
                  </th>
                  <th className="py-3 px-4 font-medium text-right">
                    {lang === 'fr' ? 'Note' : 'Rating'}
                  </th>
                  <th className="py-3 px-4 font-medium">
                    {lang === 'fr' ? 'Catégories clés' : 'Top categories'}
                  </th>
                  <th className="py-3 px-4 font-medium">
                    {lang === 'fr' ? 'Positionnement' : 'Positioning'}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {filtered.map((c) => {
                  const sellerUrl = safeExternalUrl(c.websiteUrl);
                  return (
                    <tr key={c.id} className="hover:bg-[var(--bg-muted)]/50 transition-colors">
                      <td className="py-3.5 px-4 font-medium text-[var(--text-primary)] whitespace-nowrap">
                        <span className="inline-flex items-center gap-1.5">
                          <span>{c.sellerName}</span>
                          {sellerUrl && (
                            <a
                              href={sellerUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="text-[#6366F1] hover:underline"
                              title={sellerUrl}
                            >
                              <ExternalLink className="h-3 w-3" />
                            </a>
                          )}
                        </span>
                      </td>
                      <td className="py-3.5 px-4 text-xs text-[var(--text-secondary)] whitespace-nowrap">
                        {c.platform}
                      </td>
                      <td className="py-3.5 px-4 text-right font-mono tabular-nums">
                        {c.productsTracked}
                      </td>
                      <td className="py-3.5 px-4 text-right font-mono tabular-nums whitespace-nowrap">
                        {c.avgPriceMad !== null
                          ? formatCurrency(c.avgPriceMad, currency, c.currency)
                          : 'Non disponible'}
                      </td>
                      <td
                        className={`py-3.5 px-4 text-right font-mono tabular-nums whitespace-nowrap ${
                          c.avgPriceGapPct !== null && c.avgPriceGapPct < 0
                            ? 'text-[#10B981]'
                            : 'text-[#F59E0B]'
                        }`}
                      >
                        {c.avgPriceGapPct !== null ? formatPercent(c.avgPriceGapPct) : 'Non disponible'}
                      </td>
                      <td className="py-3.5 px-4 text-right font-mono tabular-nums whitespace-nowrap">
                        <span className="inline-flex items-center gap-1">
                          <Star className="h-3.5 w-3.5 text-[#F59E0B] fill-[#F59E0B]" />
                          {c.avgRating !== null ? c.avgRating.toFixed(1) : 'Non disponible'}
                        </span>
                      </td>
                      <td className="py-3.5 px-4 text-xs text-[var(--text-secondary)]">
                        {c.topCategories.join(' · ') || 'Non disponible'}
                      </td>
                      <td className="py-3.5 px-4 text-xs font-medium text-[var(--text-primary)] whitespace-nowrap">
                        {c.positioning}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
