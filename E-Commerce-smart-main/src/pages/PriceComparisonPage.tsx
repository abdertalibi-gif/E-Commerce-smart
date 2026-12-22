import { useMemo, useState } from 'react';
import { AlertTriangle, CheckCircle2, Download, ExternalLink, ShieldCheck } from 'lucide-react';
import type { Currency, Language } from '../types';
import { exportRowsToCsv, formatCurrency, formatDateShort, safeExternalUrl } from '../lib/utils';
import { getUiCopy } from '../lib/i18n';
import { useAsyncData } from '../hooks/useAsyncData';
import { intelligenceService } from '../services/intelligenceService';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Select } from '../components/ui/input';
import { ComparisonChart } from '../components/comparison/ComparisonChart';
import { LiveStatusBanner } from '../components/common/LiveStatusBanner';
import { EmptyStateView, ErrorStateView, LoadingSkeletonGrid } from '../components/common/StateViews';

interface PriceComparisonPageProps {
  currency: Currency;
  lang: Language;
  globalSearch: string;
  apiBaseUrl: string;
}

export function PriceComparisonPage({
  currency,
  lang,
  globalSearch,
  apiBaseUrl,
}: PriceComparisonPageProps) {
  const copy = getUiCopy(lang);
  const { data: comparisons, loading, error, reload } = useAsyncData(
    () => intelligenceService.getComparisons(apiBaseUrl),
    [apiBaseUrl]
  );

  const [categoryFilter, setCategoryFilter] = useState<string>('all');
  const [selectedId, setSelectedId] = useState<string>('');

  const filtered = useMemo(() => {
    if (!comparisons) return [];
    const q = globalSearch.trim().toLowerCase();
    return comparisons.filter((c) => {
      const matchCat = categoryFilter === 'all' || c.category === categoryFilter;
      const matchQuery =
        !q ||
        c.productName.toLowerCase().includes(q) ||
        c.modelRef.toLowerCase().includes(q) ||
        c.brand.toLowerCase().includes(q);
      return matchCat && matchQuery;
    });
  }, [comparisons, categoryFilter, globalSearch]);

  const dynamicPlatforms = useMemo(() => {
    const set = new Set<string>();
    for (const row of filtered) {
      for (const offer of row.offers) {
        set.add(offer.platform);
      }
    }
    return Array.from(set).slice(0, 4);
  }, [filtered]);

  const activeEntry = useMemo(() => {
    if (filtered.length === 0) return null;
    return filtered.find((c) => c.id === selectedId) ?? filtered[0];
  }, [filtered, selectedId]);

  const handleExportCsv = () => {
    if (filtered.length === 0) return;
    const headers = [
      'Référence Modèle',
      'Produit',
      'Catégorie',
      'Devise',
      ...dynamicPlatforms.map((p) => `Prix ${p}`),
      'Écart',
      'Écart (%)',
      'Vendeur le moins cher',
      'Comparable',
      'URLs Sources',
      'Dernière collecte',
    ];
    const rows = filtered.map((c) => [
      c.modelRef,
      c.productName,
      c.category,
      c.currency ?? 'Non disponible',
      ...dynamicPlatforms.map((p) => c.offers.find((o) => o.platform === p)?.price ?? ''),
      c.spreadAmount ?? 'Non disponible',
      c.spreadPct !== null ? `${c.spreadPct.toFixed(1)}%` : 'Non disponible',
      c.cheapestPlatform,
      c.comparable === false ? 'Non' : 'Oui',
      c.offers.map((o) => o.sourceUrl).filter(Boolean).join(' | '),
      c.lastCollectedAt ?? '',
    ]);
    exportRowsToCsv('comparaison_prix_live.csv', headers, rows);
  };

  if (loading) return <LoadingSkeletonGrid rows={5} />;
  if (error || !comparisons) {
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
    <div className="space-y-6">
      <LiveStatusBanner
        lang={lang}
        lastUpdatedAt={comparisons[0]?.lastCollectedAt ?? null}
      />

      {/* Strict Matching Methodology Note + Controls */}
      <div className="rounded-xl bg-[var(--bg-card)] border border-[var(--border-subtle)] p-4 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-start gap-3 max-w-2xl">
          <ShieldCheck className="h-5 w-5 text-[#10B981] shrink-0 mt-0.5" />
          <div className="text-xs text-[var(--text-secondary)] leading-relaxed">
            <span className="font-semibold text-[var(--text-primary)]">
              {lang === 'fr'
                ? 'Appariement strict par référence, devise et validité'
                : 'Strict Reference, Currency & Validity Matching'}
            </span>
            <span className="mx-1.5" aria-hidden="true">·</span>
            {lang === 'fr'
              ? 'Seules les offres vérifiées dans une même devise sont comparées sans conversion arbitraire.'
              : 'Only verified offers in the same currency are compared without arbitrary FX conversion.'}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <Select
            aria-label="Filtrer par catégorie"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
          >
            <option value="all">{lang === 'fr' ? 'Toutes catégories' : 'All categories'}</option>
            {Array.from(new Set(comparisons.map((c) => c.category))).map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </Select>

          <Button variant="primary" size="md" onClick={handleExportCsv} disabled={filtered.length === 0}>
            <Download className="h-4 w-4" />
            {copy.exportCsv}
          </Button>
        </div>
      </div>

      {comparisons.length === 0 ? (
        <EmptyStateView
          title={
            lang === 'fr'
              ? 'Aucune comparaison multi-vendeurs disponible'
              : 'No cross-platform comparisons available'
          }
          description={
            lang === 'fr'
              ? 'Source : /api/v1/comparison · Aucune référence avec offres comparables validées dans la même devise.'
              : 'Source: /api/v1/comparison · No product references with comparable single-currency offers yet.'
          }
          actionLabel={copy.retry}
          onAction={reload}
        />
      ) : filtered.length === 0 ? (
        <EmptyStateView
          title={copy.emptyTitle}
          description={copy.emptyDesc}
          actionLabel={copy.resetFilters}
          onAction={() => setCategoryFilter('all')}
        />
      ) : (
        <>
          {/* Interactive Chart for Selected Product */}
          {activeEntry && (
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <CardTitle>{activeEntry.productName}</CardTitle>
                    <CardDescription>
                      {activeEntry.modelRef} · {activeEntry.specsSummary}
                      {activeEntry.currency ? ` · Devise : ${activeEntry.currency}` : ''}
                    </CardDescription>
                  </div>
                  <div className="text-right font-mono text-xs tabular-nums">
                    <div className="text-[#10B981] font-semibold">
                      {lang === 'fr' ? 'Moins cher :' : 'Cheapest:'} {activeEntry.cheapestPlatform}
                      {activeEntry.minPrice !== null
                        ? ` (${formatCurrency(
                            activeEntry.minPrice,
                            currency,
                            activeEntry.currency
                          )})`
                        : ''}
                    </div>
                    <div className="text-[var(--text-muted)]">
                      {lang === 'fr' ? 'Écart max :' : 'Max spread:'}{' '}
                      {activeEntry.spreadAmount !== null && activeEntry.spreadPct !== null ? (
                        <>
                          {formatCurrency(
                            activeEntry.spreadAmount,
                            currency,
                            activeEntry.currency
                          )}{' '}
                          (+{activeEntry.spreadPct.toFixed(1)}%)
                        </>
                      ) : lang === 'fr' ? (
                        'Données indisponibles (une seule offre)'
                      ) : (
                        'Data unavailable (single offer)'
                      )}
                    </div>
                  </div>
                </div>
                {activeEntry.coherenceWarnings && activeEntry.coherenceWarnings.length > 0 && (
                  <div className="mt-2 rounded-lg bg-[#F59E0B]/10 border border-[#F59E0B]/30 px-3 py-2 text-xs text-[#F59E0B] flex items-center gap-2">
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                    <span>{activeEntry.coherenceWarnings.join(' · ')}</span>
                  </div>
                )}
              </CardHeader>
              <CardContent>
                <ComparisonChart entry={activeEntry} currency={currency} />
              </CardContent>
            </Card>
          )}

          {/* Comparison Table */}
          <Card>
            <CardHeader>
              <CardTitle>
                {lang === 'fr'
                  ? 'Tableau Comparatif Multi-Vendeurs (LIVE)'
                  : 'Cross-Platform Comparison Matrix (LIVE)'}
              </CardTitle>
              <CardDescription>
                {lang === 'fr'
                  ? 'Cliquez sur une ligne pour afficher son graphique comparatif ci-dessus.'
                  : 'Click any row to inspect its platform price chart above.'}
              </CardDescription>
            </CardHeader>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-sm">
                  <thead>
                    <tr className="border-y border-[var(--border-subtle)] text-xs text-[var(--text-secondary)]">
                      <th className="py-3 px-4 font-medium">
                        {lang === 'fr' ? 'Produit & Référence' : 'Product & Reference'}
                      </th>
                      {dynamicPlatforms.map((plat) => (
                        <th key={plat} className="py-3 px-4 font-medium text-right">
                          {plat}
                        </th>
                      ))}
                      <th className="py-3 px-4 font-medium text-right">
                        {lang === 'fr' ? 'Écart' : 'Spread'}
                      </th>
                      <th className="py-3 px-4 font-medium">
                        {lang === 'fr' ? 'Moins cher' : 'Cheapest'}
                      </th>
                      <th className="py-3 px-4 font-medium">
                        {lang === 'fr' ? 'Disponibilité' : 'Availability'}
                      </th>
                      <th className="py-3 px-4 font-medium text-right">
                        {lang === 'fr' ? 'Collecte' : 'Collected'}
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {filtered.map((row) => {
                      const isSelected = activeEntry?.id === row.id;
                      const rowCurrency = row.currency;

                      return (
                        <tr
                          key={row.id}
                          onClick={() => setSelectedId(row.id)}
                          className={`cursor-pointer transition-colors ${
                            isSelected ? 'bg-[#6366F1]/8' : 'hover:bg-[var(--bg-muted)]/50'
                          }`}
                        >
                          <td className="py-3.5 px-4 min-w-[230px]">
                            <div className="font-medium text-[var(--text-primary)]">
                              {row.productName}
                            </div>
                            <div className="text-xs text-[var(--text-muted)] font-mono mt-0.5">
                              {row.modelRef} · {rowCurrency ?? 'Non disponible'}
                            </div>
                          </td>
                          {dynamicPlatforms.map((plat) => {
                            const offer = row.offers.find((o) => o.platform === plat);
                            const offerUrl = offer ? safeExternalUrl(offer.sourceUrl) : null;
                            return (
                              <td
                                key={plat}
                                className="py-3.5 px-4 text-right font-mono tabular-nums whitespace-nowrap"
                              >
                                {offer ? (
                                  <span className="inline-flex items-center gap-1 justify-end">
                                    <span>
                                      {formatCurrency(
                                        offer.price,
                                        currency,
                                        offer.currency ?? rowCurrency
                                      )}
                                    </span>
                                    {offerUrl && (
                                      <a
                                        href={offerUrl}
                                        target="_blank"
                                        rel="noopener noreferrer"
                                        onClick={(e) => e.stopPropagation()}
                                        className="text-[#6366F1] hover:underline"
                                      >
                                        <ExternalLink className="h-3 w-3" />
                                      </a>
                                    )}
                                  </span>
                                ) : (
                                  '—'
                                )}
                              </td>
                            );
                          })}
                          <td className="py-3.5 px-4 text-right font-mono tabular-nums whitespace-nowrap">
                            {row.spreadAmount !== null && row.spreadPct !== null ? (
                              <>
                                <div className="text-[var(--text-primary)] font-medium">
                                  {formatCurrency(row.spreadAmount, currency, rowCurrency)}
                                </div>
                                <div className="text-xs text-[#F59E0B]">
                                  +{row.spreadPct.toFixed(1)}%
                                </div>
                              </>
                            ) : (
                              <span className="text-xs text-[var(--text-muted)]">Non disponible</span>
                            )}
                          </td>
                          <td className="py-3.5 px-4 whitespace-nowrap">
                            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#10B981]">
                              <CheckCircle2 className="h-3.5 w-3.5" />
                              {row.cheapestPlatform}
                            </span>
                          </td>
                          <td className="py-3.5 px-4 text-xs text-[var(--text-secondary)] whitespace-nowrap">
                            {row.offers.every((o) => o.availability === 'in_stock')
                              ? lang === 'fr'
                                ? 'Vérifiée · En stock'
                                : 'Verified · In stock'
                              : lang === 'fr'
                                ? 'Vérifiée · Variable'
                                : 'Verified · Mixed'}
                          </td>
                          <td className="py-3.5 px-4 text-right font-mono text-xs text-[var(--text-muted)] whitespace-nowrap">
                            {row.lastCollectedAt ? formatDateShort(row.lastCollectedAt, lang) : '—'}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
