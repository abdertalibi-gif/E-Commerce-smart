import { useState } from 'react';
import { ExternalLink, Play, RefreshCw, Settings2 } from 'lucide-react';
import type { Language, LiveDataSourceItem } from '../types';
import { formatDateShort, safeExternalUrl } from '../lib/utils';
import { getUiCopy } from '../lib/i18n';
import { useAsyncData } from '../hooks/useAsyncData';
import { getDatabaseSourceLabel, intelligenceService } from '../services/intelligenceService';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { ModalDialog } from '../components/ui/dialog';
import { LiveStatusBanner } from '../components/common/LiveStatusBanner';
import { ErrorStateView, LoadingSkeletonGrid } from '../components/common/StateViews';

export function DataSourcesPage({
  lang,
  apiBaseUrl,
}: {
  lang: Language;
  apiBaseUrl: string;
}) {
  const copy = getUiCopy(lang);
  const [inspectedLiveSource, setInspectedLiveSource] = useState<LiveDataSourceItem | null>(null);

  // Token conservé uniquement en mémoire React (jamais en localStorage)
  const [scraperKey, setScraperKey] = useState('');
  const [runningSource, setRunningSource] = useState<string | null>(null);
  const [triggerError, setTriggerError] = useState<string | null>(null);
  const [triggerSuccess, setTriggerSuccess] = useState<string | null>(null);

  const liveQuery = useAsyncData(async () => {
    const [sources, jobs, health] = await Promise.all([
      intelligenceService.getLiveScrapingSources(apiBaseUrl),
      intelligenceService.getLiveScrapingJobs(apiBaseUrl),
      intelligenceService.checkBackendHealth(apiBaseUrl),
    ]);
    return { sources, jobs, health };
  }, [apiBaseUrl]);

  const handleRunScraper = async (
    sourceId: 'amazon' | 'jumia' | 'ultrapc' | 'authorized_catalog'
  ) => {
    setTriggerError(null);
    setTriggerSuccess(null);
    if (!scraperKey.trim()) {
      setTriggerError(
        lang === 'fr'
          ? 'Veuillez saisir la clé SCRAPER_API_KEY côté serveur pour exécuter une collecte.'
          : 'Please enter the server SCRAPER_API_KEY to trigger a collection job.'
      );
      return;
    }
    setRunningSource(sourceId);
    try {
      const job = await intelligenceService.triggerLiveScrapingJob(
        sourceId,
        scraperKey.trim(),
        1,
        apiBaseUrl
      );
      setTriggerSuccess(
        lang === 'fr'
          ? `Job #${job.id} (${job.source}) terminé avec statut "${job.status}" · ${job.productsCollected} produit(s) collecté(s).`
          : `Job #${job.id} (${job.source}) finished with status "${job.status}" · ${job.productsCollected} product(s) collected.`
      );
      liveQuery.reload();
    } catch (err: unknown) {
      setTriggerError(err instanceof Error ? err.message : 'Erreur lors du lancement.');
    } finally {
      setRunningSource(null);
    }
  };

  if (liveQuery.loading) return <LoadingSkeletonGrid rows={4} />;
  if (liveQuery.error || !liveQuery.data) {
    return (
      <div className="space-y-4">
        <LiveStatusBanner lang={lang} />
        <ErrorStateView
          title={lang === 'fr' ? 'Backend inaccessible' : 'Backend Unreachable'}
          message={liveQuery.error ?? 'Erreur de connexion'}
          retryLabel={copy.retry}
          onRetry={liveQuery.reload}
        />
      </div>
    );
  }

  const { sources, jobs, health } = liveQuery.data;
  const latestJobTime = jobs[0]?.finishedAt ?? jobs[0]?.startedAt ?? null;
  const databaseSourceLabel = getDatabaseSourceLabel(health.database);

  return (
    <div className="space-y-6">
      <LiveStatusBanner
        lang={lang}
        sourceLabel={`${databaseSourceLabel} · Scheduler ${health.scheduler_running ? 'actif' : 'inactif'}`}
        lastUpdatedAt={latestJobTime}
      />

      {/* Authenticated Scraper Trigger Control */}
      <Card>
        <CardHeader>
          <CardTitle>
            {lang === 'fr'
              ? 'Déclenchement Authentifié des Collectes (POST /api/v1/scraping/jobs)'
              : 'Authenticated Collection Trigger (POST /api/v1/scraping/jobs)'}
          </CardTitle>
          <CardDescription>
            {lang === 'fr'
              ? 'Les endpoints de scraping sont protégés côté serveur par Bearer SCRAPER_API_KEY (conservée uniquement en mémoire).'
              : 'Scraping trigger endpoints are protected server-side via Bearer SCRAPER_API_KEY (kept in memory only).'}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap items-center gap-3">
            <Input
              type="password"
              value={scraperKey}
              onChange={(e) => setScraperKey(e.target.value)}
              placeholder="SCRAPER_API_KEY (Bearer token)"
              className="max-w-sm"
            />
            <Button variant="outline" size="md" onClick={liveQuery.reload}>
              <RefreshCw className="h-4 w-4" />
              {lang === 'fr' ? 'Actualiser' : 'Refresh'}
            </Button>
          </div>
          {triggerError && (
            <div className="text-xs text-[#EF4444] font-medium">{triggerError}</div>
          )}
          {triggerSuccess && (
            <div className="text-xs text-[#10B981] font-medium">{triggerSuccess}</div>
          )}
        </CardContent>
      </Card>

      {/* Live Sources Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        {sources.map((src) => {
          const statusColor =
            src.connectionStatus === 'ready'
              ? 'text-[#10B981]'
              : src.connectionStatus === 'blocked_policy' ||
                  src.connectionStatus === 'source_unavailable' ||
                  src.connectionStatus === 'failed'
                ? 'text-[#EF4444]'
                : 'text-[#F59E0B]';
          const extBaseUrl = safeExternalUrl(src.baseUrl);

          return (
            <Card key={src.id} className="flex flex-col justify-between">
              <CardHeader>
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <CardTitle className="truncate">{src.name}</CardTitle>
                    <CardDescription className="font-mono text-[11px] truncate">
                      {extBaseUrl ? (
                        <a
                          href={extBaseUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 hover:underline text-[#6366F1]"
                        >
                          <span>{src.baseUrl}</span>
                          <ExternalLink className="h-3 w-3 shrink-0" />
                        </a>
                      ) : (
                        src.baseUrl
                      )}
                    </CardDescription>
                  </div>
                  <span className={`font-mono text-[11px] font-semibold shrink-0 ${statusColor}`}>
                    {src.connectionStatus}
                  </span>
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] p-3 text-xs space-y-1.5">
                  <div>
                    <span className="text-[var(--text-muted)]">Mode : </span>
                    <span className="text-[var(--text-primary)]">{src.scraperMode}</span>
                  </div>
                  <div>
                    <span className="text-[var(--text-muted)]">Dernier statut : </span>
                    <span className="font-mono text-[var(--text-primary)]">
                      {src.lastJobStatus ?? 'aucun job'}
                    </span>
                  </div>
                  <div>
                    <span className="text-[var(--text-muted)]">Dernière collecte : </span>
                    <span className="font-mono text-[var(--text-primary)]">
                      {src.lastCollectedAt ? formatDateShort(src.lastCollectedAt, lang) : 'Aucune'}
                    </span>
                  </div>
                  <div>
                    <span className="text-[var(--text-muted)]">Produits collectés : </span>
                    <span className="font-mono tabular-nums text-[var(--text-primary)]">
                      {src.productsScraped}
                    </span>
                  </div>
                </div>

                <div className="flex items-center justify-between gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setInspectedLiveSource(src)}
                  >
                    <Settings2 className="h-3.5 w-3.5" />
                    {lang === 'fr' ? 'Politique' : 'Policy'}
                  </Button>
                  <Button
                    variant="primary"
                    size="sm"
                    disabled={runningSource === src.id}
                    onClick={() =>
                      handleRunScraper(
                        src.id as 'amazon' | 'jumia' | 'ultrapc' | 'authorized_catalog'
                      )
                    }
                  >
                    <Play className="h-3.5 w-3.5" />
                    {runningSource === src.id
                      ? lang === 'fr'
                        ? 'En cours…'
                        : 'Running…'
                      : !src.isExecutable
                        ? lang === 'fr'
                          ? 'Tester politique'
                          : 'Check policy'
                        : lang === 'fr'
                          ? 'Collecter'
                          : 'Run'}
                  </Button>
                </div>
              </CardContent>
            </Card>
          );
        })}
      </div>

      {/* Jobs History Table */}
      <Card>
        <CardHeader>
          <CardTitle>
            {lang === 'fr' ? 'Historique des Exécutions (ScrapingJobs)' : 'Execution History (ScrapingJobs)'}
          </CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {jobs.length === 0 ? (
            <div className="p-6 text-xs text-[var(--text-secondary)]">
              {lang === 'fr'
                ? 'Aucune exécution enregistrée dans la base de données pour le moment.'
                : 'No scraping jobs recorded in the database yet.'}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-sm">
                <thead>
                  <tr className="border-y border-[var(--border-subtle)] text-xs text-[var(--text-secondary)]">
                    <th className="py-2.5 px-4 font-medium">ID</th>
                    <th className="py-2.5 px-4 font-medium">Source</th>
                    <th className="py-2.5 px-4 font-medium">Statut</th>
                    <th className="py-2.5 px-4 font-medium text-right">Produits</th>
                    <th className="py-2.5 px-4 font-medium">Démarré</th>
                    <th className="py-2.5 px-4 font-medium">Notes / Erreurs</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)] text-xs">
                  {jobs.map((j) => (
                    <tr key={j.id}>
                      <td className="py-2.5 px-4 font-mono">#{j.id}</td>
                      <td className="py-2.5 px-4 font-medium">{j.source}</td>
                      <td className="py-2.5 px-4 font-mono">{j.status}</td>
                      <td className="py-2.5 px-4 text-right font-mono tabular-nums">
                        {j.productsCollected}
                      </td>
                      <td className="py-2.5 px-4 font-mono text-[var(--text-muted)]">
                        {formatDateShort(j.startedAt, lang)}
                      </td>
                      <td className="py-2.5 px-4 text-[var(--text-secondary)] max-w-md truncate">
                        {j.errors ?? '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <ModalDialog
        open={Boolean(inspectedLiveSource)}
        onClose={() => setInspectedLiveSource(null)}
        title={inspectedLiveSource?.name ?? ''}
        subtitle={inspectedLiveSource?.baseUrl}
        maxWidthClass="max-w-lg"
      >
        {inspectedLiveSource && (
          <div className="space-y-3 text-xs text-[var(--text-secondary)] leading-relaxed">
            <div>
              <strong className="text-[var(--text-primary)]">Politique d’accès : </strong>
              {inspectedLiveSource.automationPolicy}
            </div>
            <div>
              <strong className="text-[var(--text-primary)]">Observations : </strong>
              {inspectedLiveSource.notes}
            </div>
          </div>
        )}
      </ModalDialog>
    </div>
  );
}
