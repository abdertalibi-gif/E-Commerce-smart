import { AlertTriangle, CheckCircle2, RefreshCw, ShieldCheck } from 'lucide-react';
import type { Language } from '../types';
import { getUiCopy } from '../lib/i18n';
import { useAsyncData } from '../hooks/useAsyncData';
import { intelligenceService } from '../services/intelligenceService';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { LiveStatusBanner } from '../components/common/LiveStatusBanner';
import { ErrorStateView, LoadingSkeletonGrid } from '../components/common/StateViews';

export function DataQualityPage({
  lang,
  apiBaseUrl,
}: {
  lang: Language;
  apiBaseUrl: string;
}) {
  const copy = getUiCopy(lang);
  const { data, loading, error, reload } = useAsyncData(
    () => intelligenceService.getMlDataQuality(apiBaseUrl),
    [apiBaseUrl]
  );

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

  const score = data.quality_score ?? null;
  const breakdown = data.status_breakdown ?? {};
  const freshness = data.freshness_rules_days ?? {};

  return (
    <div className="space-y-6">
      <LiveStatusBanner lang={lang} />

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="text-xs text-[var(--text-secondary)]">
          {lang === 'fr'
            ? 'Audit temps réel de complétude, fraîcheur par source, doublons et isolation des devises (/api/v1/ml/data-quality)'
            : 'Real-time audit of completeness, source freshness, duplicates, and currency isolation'}
        </div>
        <Button variant="outline" size="sm" onClick={reload}>
          <RefreshCw className="h-3.5 w-3.5" />
          {lang === 'fr' ? 'Actualiser' : 'Refresh'}
        </Button>
      </div>

      {/* Top KPI Summary */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <Card className="p-4">
          <div className="text-xs text-[var(--text-secondary)]">
            {lang === 'fr' ? 'Score Qualité Global' : 'Overall Quality Score'}
          </div>
          <div className="font-mono text-2xl font-bold text-[#10B981] mt-1 tabular-nums">
            {score !== null ? `${score.toFixed(1)} / 100` : 'Non disponible'}
          </div>
          <div className="text-[11px] text-[var(--text-muted)] mt-1">
            URL (25%) · Validité (30%) · Fraîcheur (25%) · Unicité (20%)
          </div>
        </Card>

        <Card className="p-4">
          <div className="text-xs text-[var(--text-secondary)]">
            {lang === 'fr' ? 'Doublons Détectés' : 'Detected Duplicates'}
          </div>
          <div className="font-mono text-2xl font-bold text-[var(--text-primary)] mt-1 tabular-nums">
            {(data.counts.duplicate_product_names ?? 0) + data.duplicate_skus}
          </div>
          <div className="text-[11px] text-[var(--text-muted)] mt-1">
            {data.duplicate_skus} SKU · {data.counts.duplicate_product_names ?? 0} noms normalisés
          </div>
        </Card>

        <Card className="p-4">
          <div className="text-xs text-[var(--text-secondary)]">
            {lang === 'fr' ? 'Observations Expirées (STALE)' : 'Stale Observations'}
          </div>
          <div className="font-mono text-2xl font-bold text-[#F59E0B] mt-1 tabular-nums">
            {data.counts.stale_observations ?? 0}
          </div>
          <div className="text-[11px] text-[var(--text-muted)] mt-1">
            {data.counts.unverified_prices ?? 0} non vérifiés · {data.invalid_prices} rejetés
          </div>
        </Card>

        <Card className="p-4">
          <div className="text-xs text-[var(--text-secondary)]">
            {lang === 'fr' ? 'URLs Source Manquantes' : 'Missing Source URLs'}
          </div>
          <div className="font-mono text-2xl font-bold text-[var(--text-primary)] mt-1 tabular-nums">
            {(data.counts.missing_product_urls ?? 0) + (data.counts.missing_price_urls ?? 0)}
          </div>
          <div className="text-[11px] text-[var(--text-muted)] mt-1">
            {data.counts.missing_product_urls ?? 0} produits · {data.counts.missing_price_urls ?? 0} prix
          </div>
        </Card>
      </div>

      {/* Status Breakdown + Freshness Rules */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>
              {lang === 'fr' ? 'Répartition par Statut de Vérification' : 'Verification Status Breakdown'}
            </CardTitle>
            <CardDescription>
              {lang === 'fr'
                ? 'Seules les observations VERIFIED sont exploitées dans les analyses LIVE et ML'
                : 'Only VERIFIED observations are used in LIVE analytics and ML training'}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {Object.keys(breakdown).length === 0 ? (
              <div className="text-xs text-[var(--text-muted)]">Non disponible</div>
            ) : (
              Object.entries(breakdown).map(([statusKey, count]) => (
                <div
                  key={statusKey}
                  className="flex items-center justify-between py-2 border-b last:border-b-0 border-[var(--border-subtle)] text-xs"
                >
                  <span className="font-mono font-semibold text-[var(--text-primary)]">{statusKey}</span>
                  <span className="font-mono tabular-nums text-[var(--text-secondary)]">{count} obs.</span>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>
              {lang === 'fr' ? 'Règles de Fraîcheur & Devises' : 'Freshness Rules & Currencies'}
            </CardTitle>
            <CardDescription>
              {lang === 'fr'
                ? 'Durée maximale de validité définie par connecteur et séparation monétaire'
                : 'Max age threshold per source and strict currency separation'}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            <div className="space-y-2">
              {Object.entries(freshness).map(([src, days]) => (
                <div key={src} className="flex items-center justify-between">
                  <span className="font-mono text-[var(--text-secondary)]">{src}</span>
                  <span className="font-mono font-semibold text-[var(--text-primary)]">{days} jours</span>
                </div>
              ))}
            </div>
            <div className="pt-3 border-t border-[var(--border-subtle)]">
              <div className="font-medium text-[var(--text-secondary)] mb-1.5">
                {lang === 'fr' ? 'Devises observées :' : 'Observed currencies:'}
              </div>
              <div className="flex flex-wrap gap-2">
                {Object.entries(data.currencies_present).map(([curr, cnt]) => (
                  <span
                    key={curr}
                    className="rounded-md bg-[var(--bg-app)] border border-[var(--border-subtle)] px-2.5 py-1 font-mono"
                  >
                    {curr}: {cnt}
                  </span>
                ))}
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* ML Readiness & Audit Warnings */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>{lang === 'fr' ? 'Éligibilité Pipeline ML' : 'ML Pipeline Readiness'}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2.5 text-xs">
            {Object.entries(data.readiness).map(([gate, ok]) => (
              <div key={gate} className="flex items-center justify-between py-1">
                <span className="font-mono text-[var(--text-secondary)]">{gate}</span>
                <span
                  className={`inline-flex items-center gap-1 font-semibold ${
                    ok ? 'text-[#10B981]' : 'text-[#F59E0B]'
                  }`}
                >
                  {ok ? <CheckCircle2 className="h-3.5 w-3.5" /> : <AlertTriangle className="h-3.5 w-3.5" />}
                  {ok ? 'Éligible' : 'Données insuffisantes'}
                </span>
              </div>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-[#6366F1]" />
              <span>{lang === 'fr' ? 'Alertes & Limites Scientifiques' : 'Audit Warnings & Limitations'}</span>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {data.warnings.length === 0 ? (
              <div className="text-[#10B981]">Aucune alerte critique détectée.</div>
            ) : (
              data.warnings.map((w, idx) => (
                <div
                  key={idx}
                  className="rounded-lg bg-[#F59E0B]/10 border border-[#F59E0B]/30 px-3 py-2 text-[var(--text-primary)]"
                >
                  {w}
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
