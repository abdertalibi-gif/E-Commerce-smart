import { useState } from 'react';
import { Download, FileJson, FileSpreadsheet } from 'lucide-react';
import type { Currency, Language } from '../types';
import { exportRowsToCsv, formatCurrency } from '../lib/utils';
import { getUiCopy } from '../lib/i18n';
import { useAsyncData } from '../hooks/useAsyncData';
import { intelligenceService } from '../services/intelligenceService';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { LiveStatusBanner } from '../components/common/LiveStatusBanner';
import { ErrorStateView, LoadingSkeletonGrid } from '../components/common/StateViews';

export function ReportsPage({
  currency,
  lang,
  apiBaseUrl,
}: {
  currency: Currency;
  lang: Language;
  apiBaseUrl: string;
}) {
  const copy = getUiCopy(lang);
  const [lastExportMsg, setLastExportMsg] = useState<string | null>(null);

  const { data, loading, error, reload } = useAsyncData(async () => {
    const [products, comparisons, competitors, reviews] = await Promise.all([
      intelligenceService.getProducts(apiBaseUrl),
      intelligenceService.getComparisons(apiBaseUrl),
      intelligenceService.getCompetitors(apiBaseUrl),
      intelligenceService.getReviews(apiBaseUrl),
    ]);
    return { products, comparisons, competitors, reviews };
  }, [apiBaseUrl]);

  if (loading) return <LoadingSkeletonGrid rows={4} />;
  if (error || !data) {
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

  const downloadJson = (filename: string, payload: unknown) => {
    const blob = new Blob([JSON.stringify(payload, null, 2)], {
      type: 'application/json;charset=utf-8',
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
    setLastExportMsg(filename);
  };

  const exportProductsCsv = () => {
    if (data.products.length === 0) return;
    const filename = 'catalogue_produits_live.csv';
    exportRowsToCsv(
      filename,
      [
        'SKU',
        'Modèle',
        'Produit',
        'Marque',
        'Catégorie',
        'Plateforme',
        'Vendeur',
        'Prix',
        'Devise',
        'Note',
        'Avis',
        'Source',
        'URL Source',
        'Statut Vérification',
        'Date',
      ],
      data.products.map((p) => [
        p.sku,
        p.modelRef,
        p.name,
        p.brand,
        p.category,
        p.platform,
        p.seller,
        p.currentPrice,
        p.currency ?? 'MAD',
        p.rating ?? '',
        p.reviewCount,
        p.source ?? '',
        p.sourceUrl ?? '',
        p.verificationStatus ?? '',
        p.collectedAt,
      ])
    );
    setLastExportMsg(filename);
  };

  const exportCompetitorsCsv = () => {
    if (data.competitors.length === 0) return;
    const filename = 'analyse_concurrents_live.csv';
    exportRowsToCsv(
      filename,
      [
        'Vendeur',
        'Plateforme',
        'Produits',
        'Prix Moyen',
        'Devise',
        'Indice Marché',
        'Note Moyenne',
        'Positionnement',
      ],
      data.competitors.map((c) => [
        c.sellerName,
        c.platform,
        c.productsTracked,
        c.avgPriceMad,
        c.currency ?? 'MAD',
        c.priceIndexVsMarket,
        c.avgRating ?? '',
        c.positioning,
      ])
    );
    setLastExportMsg(filename);
  };

  return (
    <div className="space-y-6">
      <LiveStatusBanner
        lang={lang}
        lastUpdatedAt={data.products[0]?.collectedAt ?? null}
      />

      {lastExportMsg && (
        <div className="rounded-xl bg-[#10B981]/10 border border-[#10B981]/30 px-4 py-3 text-xs text-[#10B981] font-medium">
          {lang === 'fr'
            ? `Export généré avec succès : ${lastExportMsg}`
            : `Export generated successfully: ${lastExportMsg}`}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2.5">
              <FileSpreadsheet className="h-5 w-5 text-[#6366F1]" />
              <CardTitle>
                {lang === 'fr' ? 'Catalogue Produits Normalisé' : 'Normalized Product Catalog'}
              </CardTitle>
            </div>
            <CardDescription>
              {data.products.length}{' '}
              {lang === 'fr'
                ? 'références LIVE vérifiées avec prix, vendeurs et URLs sources.'
                : 'verified LIVE records with prices, sellers, and source URLs.'}
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            <Button
              variant="primary"
              size="sm"
              onClick={exportProductsCsv}
              disabled={data.products.length === 0}
            >
              <Download className="h-3.5 w-3.5" />
              CSV
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={data.products.length === 0}
              onClick={() => downloadJson('catalogue_produits_live.json', data.products)}
            >
              <FileJson className="h-3.5 w-3.5" />
              JSON
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2.5">
              <FileSpreadsheet className="h-5 w-5 text-[#06B6D4]" />
              <CardTitle>
                {lang === 'fr' ? 'Benchmark Concurrentiel' : 'Competitor Benchmark'}
              </CardTitle>
            </div>
            <CardDescription>
              {data.competitors.length}{' '}
              {lang === 'fr'
                ? 'profils vendeurs LIVE avec indice prix et fiabilité.'
                : 'LIVE seller profiles with price index and reliability.'}
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            <Button
              variant="primary"
              size="sm"
              onClick={exportCompetitorsCsv}
              disabled={data.competitors.length === 0}
            >
              <Download className="h-3.5 w-3.5" />
              CSV
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={data.competitors.length === 0}
              onClick={() => downloadJson('analyse_concurrents_live.json', data.competitors)}
            >
              <FileJson className="h-3.5 w-3.5" />
              JSON
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2.5">
              <FileJson className="h-5 w-5 text-[#10B981]" />
              <CardTitle>
                {lang === 'fr' ? 'Matrice Comparaison Prix' : 'Cross-Platform Price Matrix'}
              </CardTitle>
            </div>
            <CardDescription>
              {data.comparisons.length}{' '}
              {lang === 'fr'
                ? 'paires équivalentes vérifiées (LIVE).'
                : 'verified SKU-matched comparisons (LIVE).'}
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            <Button
              variant="primary"
              size="sm"
              disabled={data.comparisons.length === 0}
              onClick={() => downloadJson('comparaison_prix_live.json', data.comparisons)}
            >
              <Download className="h-3.5 w-3.5" />
              JSON
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2.5">
              <FileJson className="h-5 w-5 text-[#F59E0B]" />
              <CardTitle>
                {lang === 'fr' ? 'Corpus Avis Clients' : 'Customer Reviews Corpus'}
              </CardTitle>
            </div>
            <CardDescription>
              {data.reviews.length}{' '}
              {lang === 'fr'
                ? 'avis vérifiés LIVE enregistrés en base SQL.'
                : 'verified LIVE reviews stored in SQL database.'}
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            <Button
              variant="primary"
              size="sm"
              disabled={data.reviews.length === 0}
              onClick={() => downloadJson('avis_clients_live.json', data.reviews)}
            >
              <Download className="h-3.5 w-3.5" />
              JSON
            </Button>
          </CardContent>
        </Card>
      </div>

      {/* Preview Table */}
      <Card>
        <CardHeader>
          <CardTitle>
            {lang === 'fr'
              ? 'Aperçu Synthèse Exportable (LIVE)'
              : 'Exportable Summary Preview (LIVE)'}
          </CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {data.products.length === 0 ? (
            <div className="px-6 py-8 text-center text-xs text-[var(--text-secondary)]">
              {lang === 'fr'
                ? 'Source : /api/v1/products · Dernière collecte : aucune donnée enregistrée pour le moment.'
                : 'Source: /api/v1/products · Last updated: no records collected yet.'}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-sm">
                <thead>
                  <tr className="border-y border-[var(--border-subtle)] text-xs text-[var(--text-secondary)]">
                    <th className="py-3 px-4 font-medium">SKU</th>
                    <th className="py-3 px-4 font-medium">
                      {lang === 'fr' ? 'Produit' : 'Product'}
                    </th>
                    <th className="py-3 px-4 font-medium">
                      {lang === 'fr' ? 'Plateforme' : 'Platform'}
                    </th>
                    <th className="py-3 px-4 font-medium text-right">
                      {lang === 'fr' ? 'Prix observé' : 'Observed price'}
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)]">
                  {data.products.slice(0, 5).map((p) => (
                    <tr key={p.id}>
                      <td className="py-2.5 px-4 font-mono text-xs text-[var(--text-muted)]">
                        {p.sku}
                      </td>
                      <td className="py-2.5 px-4 font-medium">{p.name}</td>
                      <td className="py-2.5 px-4 text-xs text-[var(--text-secondary)]">
                        {p.platform}
                      </td>
                      <td className="py-2.5 px-4 text-right font-mono tabular-nums">
                        {formatCurrency(p.currentPrice, currency, p.currency ?? 'MAD')}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
