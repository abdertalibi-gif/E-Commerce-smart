import { AlertTriangle, CheckCircle2, ExternalLink } from 'lucide-react';
import type { Currency, Language } from '../types';
import { formatCurrency, formatDateShort, formatPercent, safeExternalUrl } from '../lib/utils';
import { getUiCopy } from '../lib/i18n';
import { useAsyncData } from '../hooks/useAsyncData';
import { intelligenceService } from '../services/intelligenceService';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/card';
import { LiveStatusBanner } from '../components/common/LiveStatusBanner';
import { EmptyStateView, ErrorStateView, LoadingSkeletonGrid } from '../components/common/StateViews';

export function PriceMonitoringPage({
  currency,
  lang,
  apiBaseUrl,
}: {
  currency: Currency;
  lang: Language;
  apiBaseUrl: string;
}) {
  const copy = getUiCopy(lang);

  const liveAnomaliesQuery = useAsyncData(async () => {
    const [anomalies, products] = await Promise.all([
      intelligenceService.getMlAnomalies(apiBaseUrl),
      intelligenceService.getProducts(apiBaseUrl),
    ]);
    return { anomalies, products };
  }, [apiBaseUrl]);

  if (liveAnomaliesQuery.loading) return <LoadingSkeletonGrid rows={4} />;
  if (liveAnomaliesQuery.error || !liveAnomaliesQuery.data) {
    return (
      <div className="space-y-4">
        <LiveStatusBanner lang={lang} />
        <ErrorStateView
          title={copy.errorTitle}
          message={liveAnomaliesQuery.error ?? 'Erreur'}
          retryLabel={copy.retry}
          onRetry={liveAnomaliesQuery.reload}
        />
      </div>
    );
  }

  const { anomalies, products } = liveAnomaliesQuery.data;

  return (
    <div className="space-y-6">
      <LiveStatusBanner
        lang={lang}
        sourceLabel="FastAPI ML Anomaly Alerts (/api/v1/ml/anomalies)"
        lastUpdatedAt={anomalies.last_trained_at ?? null}
      />

      <div className="rounded-xl bg-[var(--bg-card)] border border-[var(--border-subtle)] p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-start gap-3">
          {anomalies.model_status === 'ready' ? (
            <CheckCircle2 className="h-5 w-5 text-[#10B981] shrink-0 mt-0.5" />
          ) : (
            <AlertTriangle className="h-5 w-5 text-[#F59E0B] shrink-0 mt-0.5" />
          )}
          <div className="text-xs text-[var(--text-secondary)]">
            <div className="font-semibold text-[var(--text-primary)]">
              {anomalies.model_status === 'ready'
                ? lang === 'fr'
                  ? `Détection d’anomalies active · ${anomalies.total_anomalies} alerte(s)`
                  : `Anomaly monitoring active · ${anomalies.total_anomalies} alert(s)`
                : anomalies.model_status === 'insufficient_data'
                  ? lang === 'fr'
                    ? 'Données insuffisantes (insufficient_data) pour la détection d’anomalies'
                    : 'Insufficient data (insufficient_data) for anomaly detection'
                  : lang === 'fr'
                    ? 'Détection d’anomalies non entraînée'
                    : 'Anomaly detection not trained'}
            </div>
            <p className="mt-0.5">
              {anomalies.message ??
                (lang === 'fr'
                  ? 'Comparaison stricte au sein de chaque groupe (produit, devise) et (catégorie, devise) par Isolation Forest + IQR.'
                  : 'Strict within-group comparison by Isolation Forest + IQR.')}
            </p>
          </div>
        </div>
        <span className="font-mono text-xs text-[var(--text-muted)]">
          {products.length} {lang === 'fr' ? 'produits en base LIVE' : 'LIVE products'}
        </span>
      </div>

      {anomalies.model_status !== 'ready' || anomalies.anomalies.length === 0 ? (
        <EmptyStateView
          title={
            anomalies.model_status === 'ready'
              ? lang === 'fr'
                ? 'Aucune anomalie tarifaire détectée'
                : 'No price anomalies detected'
              : lang === 'fr'
                ? 'En attente d’entraînement ou de données comparables'
                : 'Awaiting training or comparable data'
          }
          description={
            anomalies.message ??
            (lang === 'fr'
              ? 'Les alertes ML apparaîtront ici dès que des variations anormales confirmées par Isolation Forest + IQR seront détectées.'
              : 'ML alerts appear here once Isolation Forest + IQR confirms abnormal price shifts.')
          }
          actionLabel={copy.retry}
          onAction={liveAnomaliesQuery.reload}
        />
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>
              {lang === 'fr'
                ? 'Alertes d’Anomalies Tarifaires Détectées (LIVE)'
                : 'Detected Price Anomaly Alerts (LIVE)'}
            </CardTitle>
            <CardDescription>
              {lang === 'fr'
                ? 'Résultats réels stockés en base SQL (ml_price_anomalies)'
                : 'Real results stored in SQL database (ml_price_anomalies)'}
            </CardDescription>
          </CardHeader>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-sm">
                <thead>
                  <tr className="border-y border-[var(--border-subtle)] text-xs text-[var(--text-secondary)]">
                    <th className="py-3 px-4 font-medium">Produit</th>
                    <th className="py-3 px-4 font-medium text-right">Observé</th>
                    <th className="py-3 px-4 font-medium text-right">Référence</th>
                    <th className="py-3 px-4 font-medium text-right">Écart</th>
                    <th className="py-3 px-4 font-medium">Méthode</th>
                    <th className="py-3 px-4 font-medium">Date</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)] text-xs">
                  {anomalies.anomalies.map((a) => {
                    const matchedProd = products.find((p) => Number(p.id) === a.product_id);
                    const prodCurrency = matchedProd?.currency ?? 'MAD';
                    const extUrl = safeExternalUrl(matchedProd?.sourceUrl);
                    return (
                      <tr key={a.id}>
                        <td className="py-3 px-4 font-medium text-[var(--text-primary)]">
                          <span className="inline-flex items-center gap-1.5">
                            <span>{a.product_name}</span>
                            {extUrl && (
                              <a
                                href={extUrl}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="text-[#6366F1] hover:underline"
                                title={extUrl}
                              >
                                <ExternalLink className="h-3 w-3" />
                              </a>
                            )}
                          </span>
                        </td>
                        <td className="py-3 px-4 text-right font-mono tabular-nums">
                          {formatCurrency(a.observed_price, currency, prodCurrency)}
                        </td>
                        <td className="py-3 px-4 text-right font-mono text-[var(--text-muted)] tabular-nums">
                          {formatCurrency(a.reference_price, currency, prodCurrency)}
                        </td>
                        <td
                          className={`py-3 px-4 text-right font-mono font-semibold tabular-nums ${
                            a.pct_gap > 0 ? 'text-[#EF4444]' : 'text-[#10B981]'
                          }`}
                        >
                          {formatPercent(a.pct_gap)}
                        </td>
                        <td className="py-3 px-4 font-mono text-[var(--text-secondary)]">
                          {a.method}
                        </td>
                        <td className="py-3 px-4 font-mono text-[var(--text-muted)]">
                          {formatDateShort(a.date, lang)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
