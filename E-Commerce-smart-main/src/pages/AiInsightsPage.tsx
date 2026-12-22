import { useEffect, useState } from 'react';
import {
  AlertOctagon,
  AlertTriangle,
  CheckCircle2,
  Clock3,
  Play,
  RefreshCw,
} from 'lucide-react';
import type {
  Currency,
  Language,
  MlForecastResponse,
  MlModelState,
} from '../types';
import { formatCurrency, formatDateShort, formatPercent } from '../lib/utils';
import { getUiCopy } from '../lib/i18n';
import { useAsyncData } from '../hooks/useAsyncData';
import { useLiveRevision } from '../services/liveSync';
import { intelligenceService } from '../services/intelligenceService';
import { getInMemoryScraperApiKey, setInMemoryScraperApiKey } from '../services/sessionAuth';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input, Select } from '../components/ui/input';
import { LiveStatusBanner } from '../components/common/LiveStatusBanner';
import { ErrorStateView, LoadingSkeletonGrid } from '../components/common/StateViews';

function renderStateMeta(state: MlModelState | 'training', lang: Language) {
  switch (state) {
    case 'ready':
      return {
        label: lang === 'fr' ? 'Modèle prêt' : 'Model ready',
        color: 'text-[#10B981]',
        Icon: CheckCircle2,
      };
    case 'training':
      return {
        label: lang === 'fr' ? 'Entraînement…' : 'Training…',
        color: 'text-[#06B6D4]',
        Icon: RefreshCw,
      };
    case 'insufficient_data':
      return {
        label: lang === 'fr' ? 'Données insuffisantes' : 'Insufficient data',
        color: 'text-[#F59E0B]',
        Icon: AlertTriangle,
      };
    case 'error':
    case 'failed':
      return {
        label: lang === 'fr' ? 'Erreur' : 'Error',
        color: 'text-[#EF4444]',
        Icon: AlertOctagon,
      };
    default:
      return {
        label: lang === 'fr' ? 'Modèle non entraîné' : 'Model not trained',
        color: 'text-[#F59E0B]',
        Icon: Clock3,
      };
  }
}

export function AiInsightsPage({
  currency,
  lang,
  apiBaseUrl,
}: {
  currency: Currency;
  lang: Language;
  apiBaseUrl: string;
}) {
  const copy = getUiCopy(lang);
  // Token conservé strictement en mémoire JS (jamais en localStorage/sessionStorage)
  const [apiKey, setApiKey] = useState(() => getInMemoryScraperApiKey());
  const [training, setTraining] = useState(false);
  const [trainFeedback, setTrainFeedback] = useState<string | null>(null);
  const [trainError, setTrainError] = useState<string | null>(null);

  const liveRevision = useLiveRevision();
  const [selectedProductId, setSelectedProductId] = useState<string>('');
  const [forecastData, setForecastData] = useState<MlForecastResponse | null>(null);
  const [forecastLoading, setForecastLoading] = useState(false);
  const [forecastError, setForecastError] = useState<string | null>(null);

  const liveQuery = useAsyncData(async () => {
    const [status, overview, quality, clustering, anomalies, recommendations, products, health] =
      await Promise.all([
        intelligenceService.getMlStatus(apiBaseUrl),
        intelligenceService.getMlOverview(apiBaseUrl),
        intelligenceService.getMlDataQuality(apiBaseUrl),
        intelligenceService.getMlClustering(apiBaseUrl),
        intelligenceService.getMlAnomalies(apiBaseUrl),
        intelligenceService.getMlRecommendations(apiBaseUrl),
        intelligenceService.getProducts(apiBaseUrl),
        intelligenceService.checkBackendHealth(apiBaseUrl).catch(() => null),
      ]);
    return {
      status,
      overview,
      quality,
      clustering,
      anomalies,
      recommendations,
      products,
      authRequired: health?.auth_required ?? false,
    };
  }, [apiBaseUrl]);

  useEffect(() => {
    if (!liveQuery.data?.products.length) {
      setSelectedProductId('');
      setForecastData(null);
      return;
    }
    const firstId = liveQuery.data.products[0].id;
    setSelectedProductId((prev) =>
      prev && liveQuery.data?.products.some((p) => p.id === prev) ? prev : firstId
    );
  }, [liveQuery.data]);

  useEffect(() => {
    if (!selectedProductId) return;
    let active = true;
    setForecastLoading(true);
    setForecastError(null);
    intelligenceService
      .getMlForecast(selectedProductId, apiBaseUrl)
      .then((res) => {
        if (active) setForecastData(res);
      })
      .catch((err: unknown) => {
        if (active) {
          setForecastError(err instanceof Error ? err.message : 'Erreur de prévision');
        }
      })
      .finally(() => {
        if (active) setForecastLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedProductId, apiBaseUrl, liveRevision]);

  const handleTrainAll = async () => {
    setTrainError(null);
    setTrainFeedback(null);
    const authRequired = liveQuery.data?.authRequired ?? false;
    if (authRequired && !apiKey.trim()) {
      setTrainError(
        lang === 'fr'
          ? 'Veuillez saisir la clé SCRAPER_API_KEY pour déclencher POST /api/v1/ml/train.'
          : 'Please enter SCRAPER_API_KEY to trigger POST /api/v1/ml/train.'
      );
      return;
    }
    setTraining(true);
    try {
      const res = await intelligenceService.trainMlModels(apiKey.trim(), apiBaseUrl);
      setTrainFeedback(
        lang === 'fr'
          ? `Pipeline ML exécuté (statut global : "${res.status}").`
          : `ML pipeline completed (overall status: "${res.status}").`
      );
      liveQuery.reload();
    } catch (err: unknown) {
      setTrainError(err instanceof Error ? err.message : 'Erreur lors de l’entraînement ML.');
    } finally {
      setTraining(false);
    }
  };

  if (liveQuery.loading) return <LoadingSkeletonGrid rows={4} />;
  if (liveQuery.error || !liveQuery.data) {
    return (
      <div className="space-y-4">
        <LiveStatusBanner lang={lang} />
        <ErrorStateView
          title={lang === 'fr' ? 'API ML inaccessible' : 'ML API Unreachable'}
          message={liveQuery.error ?? 'Erreur de connexion'}
          retryLabel={copy.retry}
          onRetry={liveQuery.reload}
        />
      </div>
    );
  }

  const { status, overview, quality, clustering, anomalies, recommendations, products, authRequired } =
    liveQuery.data;

  const modelCards = [
    { key: 'sentiment', title: 'NLP Sentiment (TF-IDF + LogReg)', entry: status.models.sentiment },
    { key: 'clustering', title: 'Product Clustering (K-Means)', entry: status.models.clustering },
    { key: 'anomaly', title: 'Price Anomalies (IsoForest + IQR)', entry: status.models.anomaly },
    { key: 'forecasting', title: 'Price Forecasting (Ridge)', entry: status.models.forecasting },
    { key: 'recommendations', title: 'Price Recommendations', entry: status.models.recommendations },
  ];

  return (
    <div className="space-y-6">
      <LiveStatusBanner
        lang={lang}
        lastUpdatedAt={status.last_updated_at}
      />

      {/* Training Trigger & Global Data Readiness */}
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <CardTitle>
                {lang === 'fr'
                  ? 'Pilotage du Pipeline Machine Learning & NLP'
                  : 'Machine Learning & NLP Pipeline Control'}
              </CardTitle>
              <CardDescription className="mt-1">
                {lang === 'fr'
                  ? 'Entraînement exclusivement sur les données réelles vérifiées en base SQL (/api/v1/ml/train). Aucune donnée synthétique.'
                  : 'Model training exclusively on verified real SQL records (/api/v1/ml/train). Zero synthetic data.'}
              </CardDescription>
            </div>
            <span className="text-xs font-mono text-[var(--text-muted)]">
              {lang === 'fr' ? 'Dernière mise à jour :' : 'Last updated:'}{' '}
              {status.last_updated_at
                ? formatDateShort(status.last_updated_at, lang)
                : lang === 'fr'
                  ? 'Jamais entraîné'
                  : 'Never trained'}
            </span>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            {authRequired && (
              <Input
                type="password"
                value={apiKey}
                onChange={(e) => {
                  const val = e.target.value;
                  setApiKey(val);
                  setInMemoryScraperApiKey(val);
                }}
                placeholder="SCRAPER_API_KEY (Bearer token)"
                className="max-w-sm"
              />
            )}
            <Button variant="primary" size="md" disabled={training} onClick={handleTrainAll}>
              <Play className="h-4 w-4" />
              {training
                ? lang === 'fr'
                  ? 'Entraînement en cours…'
                  : 'Training models…'
                : lang === 'fr'
                  ? 'Lancer l’entraînement ML'
                  : 'Train ML Models'}
            </Button>
            <Button variant="outline" size="md" onClick={liveQuery.reload}>
              <RefreshCw className="h-4 w-4" />
              {lang === 'fr' ? 'Actualiser' : 'Refresh'}
            </Button>
          </div>

          {trainError && <div className="text-xs text-[#EF4444] font-medium">{trainError}</div>}
          {trainFeedback && (
            <div className="text-xs text-[#10B981] font-medium">{trainFeedback}</div>
          )}

          {/* Data Readiness Summary */}
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 pt-2">
            <div className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] p-3">
              <div className="text-[11px] text-[var(--text-muted)]">Produits vérifiés</div>
              <div className="font-mono text-lg font-semibold mt-0.5 tabular-nums">
                {quality.counts.products}
              </div>
            </div>
            <div className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] p-3">
              <div className="text-[11px] text-[var(--text-muted)]">Observations prix</div>
              <div className="font-mono text-lg font-semibold mt-0.5 tabular-nums">
                {quality.counts.price_records}
              </div>
            </div>
            <div className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] p-3">
              <div className="text-[11px] text-[var(--text-muted)]">Avis clients réels</div>
              <div className="font-mono text-lg font-semibold mt-0.5 tabular-nums">
                {quality.counts.reviews}
              </div>
            </div>
            <div className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] p-3">
              <div className="text-[11px] text-[var(--text-muted)]">Séries prévisibles (≥6 pts)</div>
              <div className="font-mono text-lg font-semibold mt-0.5 tabular-nums">
                {quality.counts.forecast_eligible_series}
              </div>
            </div>
            <div className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] p-3">
              <div className="text-[11px] text-[var(--text-muted)]">Devises</div>
              <div className="font-mono text-xs font-semibold mt-1">
                {Object.keys(quality.currencies_present).length > 0
                  ? Object.entries(quality.currencies_present)
                      .map(([c, n]) => `${c}: ${n}`)
                      .join(' · ')
                  : '—'}
              </div>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* 5 Model Status Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-4">
        {modelCards.map(({ key, title, entry }) => {
          const effectiveState = training ? 'training' : entry.state;
          const meta = renderStateMeta(effectiveState, lang);
          const StatusIcon = meta.Icon;
          return (
            <Card key={key} className="p-4 flex flex-col justify-between gap-3">
              <div>
                <div className="text-xs font-semibold text-[var(--text-primary)]">{title}</div>
                <div className={`inline-flex items-center gap-1.5 text-xs font-medium mt-2 ${meta.color}`}>
                  <StatusIcon className={`h-3.5 w-3.5 ${training ? 'animate-spin' : ''}`} />
                  <span>{meta.label}</span>
                </div>
              </div>
              <div className="text-[11px] text-[var(--text-muted)] space-y-1">
                {entry.message && <p className="line-clamp-3">{entry.message}</p>}
                <div className="font-mono">
                  {entry.last_trained_at
                    ? formatDateShort(entry.last_trained_at, lang)
                    : lang === 'fr'
                      ? 'Aucun run'
                      : 'No run'}
                </div>
              </div>
            </Card>
          );
        })}
      </div>

      {/* Clustering & Anomalies */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>
              {lang === 'fr' ? 'Segmentation Produits (K-Means)' : 'Product Clustering (K-Means)'}
            </CardTitle>
            <CardDescription>
              {clustering.model_status === 'ready' && clustering.metrics
                ? `K=${clustering.metrics.n_clusters ?? '—'} · Devise ${clustering.metrics.currency ?? '—'} · Échantillons=${clustering.metrics.usable_products ?? clustering.total_clustered} · Silhouette=${clustering.metrics.silhouette_score ?? '—'}`
                : clustering.message ??
                  (lang === 'fr'
                    ? 'En attente de données suffisantes et d’entraînement.'
                    : 'Awaiting sufficient data and training.')}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {clustering.model_status !== 'ready' || clustering.clusters.length === 0 ? (
              <div className="text-xs text-[var(--text-secondary)] py-6 text-center">
                {clustering.model_status === 'not_trained'
                  ? lang === 'fr'
                    ? 'Modèle de clustering non entraîné (minimum 4 produits avec prix valides requis).'
                    : 'Clustering model not trained yet (minimum 4 priced products required).'
                  : clustering.message ??
                    (lang === 'fr'
                      ? 'Données insuffisantes pour calculer des clusters fiables.'
                      : 'Insufficient data to compute reliable clusters.')}
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                      <th className="py-2 pr-3 font-medium">Produit</th>
                      <th className="py-2 px-3 font-medium">Segment</th>
                      <th className="py-2 pl-3 font-medium text-right">Distance</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {clustering.clusters.slice(0, 8).map((c) => (
                      <tr key={c.product_id}>
                        <td className="py-2 pr-3 font-medium text-[var(--text-primary)] truncate max-w-[190px]">
                          {c.product_name}
                        </td>
                        <td className="py-2 px-3 text-[#06B6D4]">{c.cluster_label}</td>
                        <td className="py-2 pl-3 text-right font-mono tabular-nums">
                          {c.distance_to_center.toFixed(3)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>
              {lang === 'fr'
                ? 'Anomalies Tarifaires (Isolation Forest + IQR)'
                : 'Price Anomalies (Isolation Forest + IQR)'}
            </CardTitle>
            <CardDescription>
              {anomalies.model_status === 'ready'
                ? `${anomalies.total_anomalies} anomalie(s) confirmée(s) sur ${anomalies.metrics?.observations_analyzed ?? 0} observations comparables`
                : anomalies.message ??
                  (lang === 'fr'
                    ? 'Aucune analyse d’anomalie exécutée.'
                    : 'No anomaly scan executed yet.')}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {anomalies.model_status !== 'ready' ? (
              <div className="text-xs text-[var(--text-secondary)] py-6 text-center">
                {anomalies.message ??
                  (lang === 'fr'
                    ? 'Lancez l’entraînement ML lorsque ≥ 5 observations comparables sont présentes.'
                    : 'Run ML training when ≥ 5 comparable price observations are available.')}
              </div>
            ) : anomalies.anomalies.length === 0 ? (
              <div className="text-xs text-[#10B981] py-6 text-center">
                {lang === 'fr'
                  ? 'Aucune anomalie tarifaire significative détectée dans les groupes comparables.'
                  : 'No significant price anomalies detected within comparable groups.'}
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                      <th className="py-2 pr-3 font-medium">Produit</th>
                      <th className="py-2 px-2 font-medium text-right">Observé</th>
                      <th className="py-2 px-2 font-medium text-right">Référence</th>
                      <th className="py-2 pl-2 font-medium text-right">Écart</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {anomalies.anomalies.slice(0, 8).map((a) => {
                      const prodCurrency =
                        products.find((p) => Number(p.id) === a.product_id)?.currency;
                      return (
                        <tr key={a.id}>
                          <td className="py-2 pr-3 font-medium text-[var(--text-primary)] truncate max-w-[170px]">
                            {a.product_name}
                          </td>
                          <td className="py-2 px-2 text-right font-mono tabular-nums">
                            {formatCurrency(a.observed_price, currency, prodCurrency)}
                          </td>
                          <td className="py-2 px-2 text-right font-mono text-[var(--text-muted)] tabular-nums">
                            {formatCurrency(a.reference_price, currency, prodCurrency)}
                          </td>
                          <td
                            className={`py-2 pl-2 text-right font-mono font-semibold tabular-nums ${
                              a.pct_gap > 0 ? 'text-[#EF4444]' : 'text-[#10B981]'
                            }`}
                          >
                            {formatPercent(a.pct_gap)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Forecasting & Recommendations */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>
              {lang === 'fr' ? 'Prévision Temporelle des Prix (Ridge)' : 'Price Forecasting (Ridge)'}
            </CardTitle>
            <CardDescription>
              {lang === 'fr'
                ? 'Prédictions distinctes des observations réelles · Évaluation 80/20 chronologique (≥ 6 relevés requis)'
                : 'Predictions clearly separated from real observations · 80/20 chronological split (≥ 6 points required)'}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {products.length === 0 ? (
              <div className="text-xs text-[var(--text-secondary)]">
                {lang === 'fr'
                  ? 'Aucun produit LIVE disponible pour lancer une prévision.'
                  : 'No LIVE products available for forecasting.'}
              </div>
            ) : (
              <>
                <Select
                  aria-label="Produit pour prévision"
                  value={selectedProductId}
                  onChange={(e) => setSelectedProductId(e.target.value)}
                  className="w-full"
                >
                  {products.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} ({p.platform})
                    </option>
                  ))}
                </Select>

                {forecastLoading && (
                  <div className="text-xs text-[var(--text-muted)]">
                    {lang === 'fr' ? 'Calcul de la prévision…' : 'Computing forecast…'}
                  </div>
                )}
                {forecastError && (
                  <div className="text-xs text-[#EF4444]">{forecastError}</div>
                )}
                {!forecastLoading && forecastData && forecastData.status === 'insufficient_data' && (
                  <div className="rounded-lg bg-[var(--bg-app)] border border-[#F59E0B]/35 p-3 text-xs text-[var(--text-secondary)]">
                    <div className="font-semibold text-[#F59E0B]">
                      insufficient_data ({forecastData.observations ?? 0}/{forecastData.min_required ?? 6})
                    </div>
                    <p className="mt-1">{forecastData.message}</p>
                  </div>
                )}
                {!forecastLoading && forecastData && forecastData.status === 'success' && (
                  <div className="space-y-3 text-xs">
                    <div className="grid grid-cols-3 gap-2">
                      <div className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] p-2.5">
                        <div className="text-[var(--text-muted)]">MAE (Test)</div>
                        <div className="font-mono font-semibold mt-0.5">
                          {forecastData.metrics?.mae} {forecastData.currency}
                        </div>
                      </div>
                      <div className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] p-2.5">
                        <div className="text-[var(--text-muted)]">RMSE (Test)</div>
                        <div className="font-mono font-semibold mt-0.5">
                          {forecastData.metrics?.rmse} {forecastData.currency}
                        </div>
                      </div>
                      <div className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] p-2.5">
                        <div className="text-[var(--text-muted)]">Baseline Naïve MAE</div>
                        <div className="font-mono font-semibold mt-0.5">
                          {forecastData.metrics?.baseline_naive_mae} {forecastData.currency}
                        </div>
                      </div>
                    </div>
                    {forecastData.limitation_note && (
                      <div className="rounded-lg bg-[#F59E0B]/10 border border-[#F59E0B]/30 px-3 py-2 text-xs text-[#F59E0B]">
                        {forecastData.limitation_note}
                      </div>
                    )}
                    <div className="divide-y divide-[var(--border-subtle)] rounded-lg border border-[var(--border-subtle)]">
                      {(forecastData.forecasts ?? []).map((fc) => (
                        <div key={fc.date} className="px-3 py-2 flex items-center justify-between">
                          <span className="font-mono text-[var(--text-muted)]">{fc.date} (Prédiction)</span>
                          <span className="font-mono font-semibold text-[#6366F1]">
                            {fc.predicted_price} {forecastData.currency}
                          </span>
                          <span className="font-mono text-[11px] text-[var(--text-secondary)]">
                            [{fc.lower_bound} – {fc.upper_bound}]
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>
              {lang === 'fr' ? 'Recommandations Tarifaires' : 'Intelligent Price Recommendations'}
            </CardTitle>
            <CardDescription>
              {recommendations.model_status === 'ready'
                ? `${recommendations.total} recommandation(s) calculée(s) sur pairs comparables (prédiction algorithmique)`
                : recommendations.message ??
                  (lang === 'fr'
                    ? 'En attente de données comparables et d’entraînement.'
                    : 'Awaiting comparable peers and training.')}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {recommendations.model_status !== 'ready' || recommendations.recommendations.length === 0 ? (
              <div className="text-xs text-[var(--text-secondary)] py-6 text-center">
                {recommendations.message ??
                  (lang === 'fr'
                    ? 'Aucune recommandation générée pour le moment.'
                    : 'No recommendations generated yet.')}
              </div>
            ) : (
              <div className="space-y-3">
                {recommendations.recommendations.slice(0, 5).map((rec) => (
                  <div
                    key={rec.product_id}
                    className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] p-3 text-xs space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-[var(--text-primary)] truncate">
                        {rec.product_name}
                      </span>
                      <span className="font-mono text-[#06B6D4] shrink-0">
                        {rec.positioning} · conf. {Math.round((rec.confidence ?? 0) * 100)}%
                      </span>
                    </div>
                    <div className="font-mono text-[var(--text-secondary)]">
                      Observé : {rec.current_price} → Recommandé :{' '}
                      <strong className="text-[#10B981]">{rec.recommended_price}</strong>
                    </div>
                    <p className="text-[var(--text-muted)] leading-relaxed">{rec.explanation}</p>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* EDA Summary Footer */}
      <Card>
        <CardHeader>
          <CardTitle>
            {lang === 'fr' ? 'Synthèse EDA par Devise (/api/v1/ml/overview)' : 'Currency-Isolated EDA Summary'}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {Object.keys(overview.eda_summary.price_by_currency).length === 0 ? (
            <div className="text-xs text-[var(--text-secondary)]">
              {lang === 'fr'
                ? 'Aucun enregistrement de prix valide en base de données.'
                : 'No valid price records in the database.'}
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {Object.entries(overview.eda_summary.price_by_currency).map(([curr, stats]) => (
                <div
                  key={curr}
                  className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] p-3.5 text-xs space-y-1"
                >
                  <div className="font-semibold text-[var(--text-primary)]">
                    {curr} ({stats.count} obs.)
                  </div>
                  <div className="font-mono text-[var(--text-secondary)]">
                    Moy: {stats.mean} · Méd: {stats.median}
                  </div>
                  <div className="font-mono text-[var(--text-muted)]">
                    Min: {stats.min} · Max: {stats.max} · σ: {stats.std}
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
