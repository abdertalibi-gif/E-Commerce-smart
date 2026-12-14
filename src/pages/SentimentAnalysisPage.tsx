import { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock3,
  MessageSquareText,
  Send,
  ThumbsDown,
  ThumbsUp,
} from 'lucide-react';
import type { Language, MlSentimentPredictResponse } from '../types';
import { formatDateShort } from '../lib/utils';
import { getUiCopy } from '../lib/i18n';
import { useAsyncData } from '../hooks/useAsyncData';
import { intelligenceService } from '../services/intelligenceService';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { SentimentChart } from '../components/charts/SentimentChart';
import { LiveStatusBanner } from '../components/common/LiveStatusBanner';
import { EmptyStateView, ErrorStateView, LoadingSkeletonGrid } from '../components/common/StateViews';

export function SentimentAnalysisPage({
  lang,
  apiBaseUrl,
}: {
  lang: Language;
  apiBaseUrl: string;
}) {
  const copy = getUiCopy(lang);
  const [testText, setTestText] = useState('');
  const [predicting, setPredicting] = useState(false);
  const [prediction, setPrediction] = useState<MlSentimentPredictResponse | null>(null);
  const [predictError, setPredictError] = useState<string | null>(null);

  const liveQuery = useAsyncData(
    () => intelligenceService.getMlSentimentOverview(apiBaseUrl),
    [apiBaseUrl]
  );

  const handlePredict = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!testText.trim()) return;
    setPredicting(true);
    setPredictError(null);
    try {
      const res = await intelligenceService.predictSentiment(testText.trim(), apiBaseUrl);
      setPrediction(res);
    } catch (err: unknown) {
      setPredictError(err instanceof Error ? err.message : 'Erreur d’inférence');
    } finally {
      setPredicting(false);
    }
  };

  if (liveQuery.loading) return <LoadingSkeletonGrid rows={4} />;
  if (liveQuery.error || !liveQuery.data) {
    return (
      <div className="space-y-4">
        <LiveStatusBanner lang={lang} />
        <ErrorStateView
          title={copy.errorTitle}
          message={liveQuery.error ?? 'Erreur'}
          retryLabel={copy.retry}
          onRetry={liveQuery.reload}
        />
      </div>
    );
  }

  const overview = liveQuery.data;
  const metrics = overview.evaluation_metrics;
  const isReady = overview.model_status === 'ready';

  return (
    <div className="space-y-6">
      <LiveStatusBanner
        lang={lang}
        lastUpdatedAt={overview.last_trained_at}
      />

      {/* Model Status Banner */}
      <div
        className={`rounded-xl bg-[var(--bg-card)] border p-4 flex flex-wrap items-center justify-between gap-3 ${
          isReady ? 'border-[#10B981]/35' : 'border-[#F59E0B]/35'
        }`}
      >
        <div className="flex items-start gap-3">
          {isReady ? (
            <CheckCircle2 className="h-5 w-5 text-[#10B981] shrink-0 mt-0.5" />
          ) : overview.model_status === 'insufficient_data' ? (
            <AlertTriangle className="h-5 w-5 text-[#F59E0B] shrink-0 mt-0.5" />
          ) : (
            <Clock3 className="h-5 w-5 text-[#F59E0B] shrink-0 mt-0.5" />
          )}
          <div className="text-xs leading-relaxed text-[var(--text-secondary)]">
            <div className="font-semibold text-[var(--text-primary)]">
              {isReady
                ? 'Modèle prêt · TF-IDF + Logistic Regression'
                : overview.model_status === 'insufficient_data'
                  ? lang === 'fr'
                    ? 'Données insuffisantes (insufficient_data) pour entraîner le classifieur NLP'
                    : 'Insufficient data (insufficient_data) to train the NLP classifier'
                  : lang === 'fr'
                    ? 'Modèle non entraîné — lancez /api/v1/ml/train depuis AI Insights'
                    : 'Model not trained — trigger /api/v1/ml/train from AI Insights'}
            </div>
            <p className="mt-0.5">
              {overview.message ??
                (lang === 'fr'
                  ? `${overview.total_reviews} avis réels en base · ${overview.total_analyzed} classifiés · Supervision faible par note étoilée (≥4 positif, 3 neutre, ≤2 négatif).`
                  : `${overview.total_reviews} real reviews in DB · ${overview.total_analyzed} classified · Weak supervision via star rating.`)}
            </p>
          </div>
        </div>
        {overview.last_trained_at && (
          <span className="font-mono text-xs text-[var(--text-muted)]">
            {formatDateShort(overview.last_trained_at, lang)}
          </span>
        )}
      </div>

      {/* Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <Card className="p-5">
          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span>{lang === 'fr' ? 'Avis positifs (NLP)' : 'Positive (NLP)'}</span>
            <ThumbsUp className="h-4 w-4 text-[#10B981]" />
          </div>
          <div className="font-mono text-2xl font-semibold text-[#10B981] tabular-nums mt-2">
            {overview.positive}{' '}
            <span className="text-xs text-[var(--text-muted)]">({overview.positive_pct}%)</span>
          </div>
        </Card>

        <Card className="p-5">
          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span>{lang === 'fr' ? 'Avis neutres (NLP)' : 'Neutral (NLP)'}</span>
            <MessageSquareText className="h-4 w-4 text-[#F59E0B]" />
          </div>
          <div className="font-mono text-2xl font-semibold text-[#F59E0B] tabular-nums mt-2">
            {overview.neutral}{' '}
            <span className="text-xs text-[var(--text-muted)]">({overview.neutral_pct}%)</span>
          </div>
        </Card>

        <Card className="p-5">
          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span>{lang === 'fr' ? 'Avis négatifs (NLP)' : 'Negative (NLP)'}</span>
            <ThumbsDown className="h-4 w-4 text-[#EF4444]" />
          </div>
          <div className="font-mono text-2xl font-semibold text-[#EF4444] tabular-nums mt-2">
            {overview.negative}{' '}
            <span className="text-xs text-[var(--text-muted)]">({overview.negative_pct}%)</span>
          </div>
        </Card>
      </div>

      {overview.total_reviews === 0 ? (
        <EmptyStateView
          title={lang === 'fr' ? 'Aucune donnée réelle disponible' : 'No real data available'}
          description={
            lang === 'fr'
              ? 'Aucun avis disponible en base LIVE. Collectez des avis avant d’entraîner le pipeline NLP.'
              : 'No reviews stored in LIVE database. Collect reviews before training the NLP pipeline.'
          }
          actionLabel={copy.retry}
          onAction={liveQuery.reload}
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <Card>
            <CardHeader>
              <CardTitle>
                {lang === 'fr'
                  ? 'Distribution NLP & Langues Détectées'
                  : 'NLP Distribution & Detected Languages'}
              </CardTitle>
              <CardDescription>
                {Object.entries(overview.language_distribution)
                  .map(([k, v]) => `${k.toUpperCase()}: ${v}`)
                  .join(' · ') || '—'}
              </CardDescription>
            </CardHeader>
            <CardContent>
              {isReady ? (
                <SentimentChart
                  counts={{
                    positive: overview.positive,
                    neutral: overview.neutral,
                    negative: overview.negative,
                  }}
                  lang={lang}
                  height={250}
                />
              ) : (
                <div className="h-[250px] flex flex-col items-center justify-center text-center px-4 text-xs text-[var(--text-secondary)] space-y-2">
                  <div className="font-mono font-semibold text-[#F59E0B]">
                    {overview.model_status}
                  </div>
                  <p>
                    {overview.message ??
                      (lang === 'fr'
                        ? 'Distribution NLP indisponible tant que le modèle n’est pas entraîné sur un corpus suffisant.'
                        : 'NLP sentiment distribution unavailable until trained on sufficient reviews.')}
                  </p>
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>
                {lang === 'fr' ? 'Métriques d’Évaluation (Test Set)' : 'Evaluation Metrics (Test Set)'}
              </CardTitle>
              <CardDescription>
                {metrics?.train_samples !== undefined
                  ? `Train: ${metrics.train_samples} · Test: ${metrics.test_samples} · ${metrics.labeling_method ?? ''}`
                  : lang === 'fr'
                    ? 'Métriques disponibles après entraînement sur données suffisantes'
                    : 'Metrics available after training on sufficient data'}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {!metrics || metrics.accuracy === undefined ? (
                <div className="text-xs text-[var(--text-secondary)]">
                  {lang === 'fr'
                    ? 'Aucune évaluation enregistrée pour le moment.'
                    : 'No evaluation metrics recorded yet.'}
                </div>
              ) : (
                <>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                    <div className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] p-2.5">
                      <div className="text-[var(--text-muted)]">Accuracy</div>
                      <div className="font-mono font-semibold mt-0.5">
                        {(metrics.accuracy * 100).toFixed(1)}%
                      </div>
                    </div>
                    <div className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] p-2.5">
                      <div className="text-[var(--text-muted)]">Precision (W)</div>
                      <div className="font-mono font-semibold mt-0.5">
                        {((metrics.precision_weighted ?? 0) * 100).toFixed(1)}%
                      </div>
                    </div>
                    <div className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] p-2.5">
                      <div className="text-[var(--text-muted)]">Recall (W)</div>
                      <div className="font-mono font-semibold mt-0.5">
                        {((metrics.recall_weighted ?? 0) * 100).toFixed(1)}%
                      </div>
                    </div>
                    <div className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] p-2.5">
                      <div className="text-[var(--text-muted)]">F1-Score (W)</div>
                      <div className="font-mono font-semibold mt-0.5">
                        {((metrics.f1_weighted ?? 0) * 100).toFixed(1)}%
                      </div>
                    </div>
                  </div>

                  {metrics.confusion_matrix && metrics.labels && (
                    <div className="overflow-x-auto">
                      <div className="text-[11px] font-medium text-[var(--text-secondary)] mb-1.5">
                        {lang === 'fr' ? 'Matrice de confusion (Test Set)' : 'Confusion Matrix (Test Set)'}
                      </div>
                      <table className="w-full text-xs border-collapse border border-[var(--border-subtle)]">
                        <thead>
                          <tr className="bg-[var(--bg-app)] text-[var(--text-secondary)]">
                            <th className="p-2 text-left border border-[var(--border-subtle)]">Réel \ Préd</th>
                            {metrics.labels.map((lbl) => (
                              <th key={lbl} className="p-2 text-right border border-[var(--border-subtle)]">
                                {lbl}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {metrics.confusion_matrix.map((row, idx) => (
                            <tr key={idx}>
                              <td className="p-2 font-medium border border-[var(--border-subtle)]">
                                {metrics.labels?.[idx]}
                              </td>
                              {row.map((val, cIdx) => (
                                <td
                                  key={cIdx}
                                  className="p-2 text-right font-mono tabular-nums border border-[var(--border-subtle)]"
                                >
                                  {val}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* Interactive Sentiment Predictor */}
      <Card>
        <CardHeader>
          <CardTitle>
            {lang === 'fr'
              ? 'Testeur d’Inférence NLP (POST /api/v1/ml/sentiment/predict)'
              : 'Live NLP Inference Tester (POST /api/v1/ml/sentiment/predict)'}
          </CardTitle>
          <CardDescription>
            {lang === 'fr'
              ? 'Utilise uniquement le modèle entraîné et sauvegardé (sentiment_model.joblib). Aucune règle statique.'
              : 'Uses exclusively the trained saved artifact (sentiment_model.joblib). No hardcoded keyword rules.'}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <form onSubmit={handlePredict} className="flex flex-wrap gap-3">
            <Input
              value={testText}
              onChange={(e) => setTestText(e.target.value)}
              placeholder={
                lang === 'fr'
                  ? 'Ex: Très bon ordinateur, livraison rapide sur Casablanca…'
                  : 'Enter a customer review to classify…'
              }
              className="flex-1 min-w-[260px]"
            />
            <Button type="submit" variant="primary" disabled={predicting || !testText.trim()}>
              <Send className="h-4 w-4" />
              {predicting
                ? lang === 'fr'
                  ? 'Analyse…'
                  : 'Predicting…'
                : lang === 'fr'
                  ? 'Analyser'
                  : 'Predict'}
            </Button>
          </form>
          {predictError && <div className="text-xs text-[#EF4444]">{predictError}</div>}
          {prediction && (
            <div className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] p-3 text-xs space-y-1">
              {prediction.status === 'success' ? (
                <>
                  <div>
                    <strong>Sentiment :</strong>{' '}
                    <span className="font-mono text-[#06B6D4]">{prediction.sentiment}</span> ·{' '}
                    <strong>Confiance :</strong>{' '}
                    <span className="font-mono">{Math.round((prediction.confidence ?? 0) * 100)}%</span> ·{' '}
                    <strong>Langue :</strong>{' '}
                    <span className="font-mono">{prediction.detected_language}</span>
                  </div>
                  <div className="text-[var(--text-muted)] font-mono">
                    Source : {prediction.model_source}
                  </div>
                </>
              ) : prediction.status === 'unsupported_language' ? (
                <div className="space-y-1">
                  <div className="text-[#F59E0B] font-semibold">
                    Langue non couverte ({prediction.detected_language ?? 'ar/darija'}) — prédiction abstenue
                  </div>
                  <div className="text-[var(--text-secondary)]">{prediction.message}</div>
                </div>
              ) : (
                <div className="text-[#F59E0B] font-medium">{prediction.message}</div>
              )}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
