import { useEffect, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Download,
  FileCheck2,
  FileJson,
  FileSpreadsheet,
  FileText,
  Filter,
  Layers,
  Loader2,
  Sparkles,
} from 'lucide-react';
import type { Currency, Language } from '../types';
import { exportRowsToCsv, formatCurrency } from '../lib/utils';
import { getUiCopy } from '../lib/i18n';
import { useAsyncData } from '../hooks/useAsyncData';
import { useLiveRevision } from '../services/liveSync';
import {
  intelligenceService,
  type ReportFilterPayload,
  type ReportPreviewData,
} from '../services/intelligenceService';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { LiveStatusBanner } from '../components/common/LiveStatusBanner';
import { ErrorStateView, LoadingSkeletonGrid } from '../components/common/StateViews';

const ALL_SECTIONS = [
  { id: 'executive_summary', labelFr: '1. Résumé exécutif', labelEn: '1. Executive Summary' },
  { id: 'product_analysis', labelFr: '2. Analyse des produits', labelEn: '2. Product Analysis' },
  { id: 'price_analysis', labelFr: '3. Analyse des prix', labelEn: '3. Price Analysis' },
  { id: 'competitor_analysis', labelFr: '4. Analyse concurrentielle', labelEn: '4. Competitor Analysis' },
  { id: 'customer_reviews', labelFr: '5. Avis clients', labelEn: '5. Customer Reviews' },
  { id: 'ai_ml', labelFr: '6. Intelligence Artificielle & ML', labelEn: '6. AI & Machine Learning' },
  { id: 'data_sources', labelFr: '7. Sources & qualité des données', labelEn: '7. Data Sources & Quality' },
];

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

  // Filtres et personnalisation du rapport professionnel
  const [reportTitle, setReportTitle] = useState('SMART E-COMMERCE INTELLIGENCE');
  const [period, setPeriod] = useState<'all' | '7d' | '30d' | '90d'>('all');
  const [source, setSource] = useState('all');
  const [category, setCategory] = useState('all');
  const [selectedSections, setSelectedSections] = useState<string[]>(
    ALL_SECTIONS.map((s) => s.id)
  );

  // État de l'aperçu et de la génération
  const [previewData, setPreviewData] = useState<ReportPreviewData | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [genState, setGenState] = useState<{
    loading: boolean;
    format: 'pdf' | 'excel' | 'both' | null;
    progressMsg: string | null;
    successMsg: string | null;
    errorMsg: string | null;
  }>({
    loading: false,
    format: null,
    progressMsg: null,
    successMsg: null,
    errorMsg: null,
  });

  const liveRevision = useLiveRevision();

  const { data, loading, error, reload } = useAsyncData(async () => {
    const [products, comparisons, competitors, reviews] = await Promise.all([
      intelligenceService.getProducts(apiBaseUrl),
      intelligenceService.getComparisons(apiBaseUrl),
      intelligenceService.getCompetitors(apiBaseUrl),
      intelligenceService.getReviews(apiBaseUrl),
    ]);
    return { products, comparisons, competitors, reviews };
  }, [apiBaseUrl]);

  // Récupérer l'aperçu dynamique lorsque les filtres changent
  useEffect(() => {
    let isCancelled = false;
    const fetchPreview = async () => {
      setPreviewLoading(true);
      try {
        const payload: ReportFilterPayload = {
          title: reportTitle.trim() || 'SMART E-COMMERCE INTELLIGENCE',
          period,
          source,
          category,
          sections: selectedSections,
        };
        const prev = await intelligenceService.getReportPreview(payload, apiBaseUrl);
        if (!isCancelled) {
          setPreviewData(prev);
        }
      } catch (err: unknown) {
        console.warn('Preview fetch warning:', err);
      } finally {
        if (!isCancelled) setPreviewLoading(false);
      }
    };
    fetchPreview();
    return () => {
      isCancelled = true;
    };
  }, [apiBaseUrl, reportTitle, period, source, category, selectedSections, liveRevision]);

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

  // Liste des catégories et sources uniques pour les sélecteurs
  const categoriesList = Array.from(new Set(data.products.map((p) => p.category))).filter(Boolean);
  const sourcesList = Array.from(
    new Set([
      ...data.products.map((p) => p.source).filter(Boolean),
      ...data.competitors.map((c) => c.platform).filter(Boolean),
    ])
  );

  const toggleSection = (sectionId: string) => {
    setSelectedSections((prev) =>
      prev.includes(sectionId) ? prev.filter((id) => id !== sectionId) : [...prev, sectionId]
    );
  };

  const triggerBlobDownload = (blob: Blob, defaultFilename: string, filenameHeader?: string) => {
    const filename = filenameHeader || defaultFilename;
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  const handleGeneratePdf = async () => {
    setGenState({
      loading: true,
      format: 'pdf',
      progressMsg: lang === 'fr' ? 'Génération du rapport PDF en cours (ReportLab)...' : 'Generating PDF report (ReportLab)...',
      successMsg: null,
      errorMsg: null,
    });
    try {
      const payload: ReportFilterPayload = {
        title: reportTitle.trim() || 'SMART E-COMMERCE INTELLIGENCE',
        period,
        source,
        category,
        sections: selectedSections,
      };
      const res = await intelligenceService.downloadReportPdf(payload, apiBaseUrl);
      const defaultName = `rapport_ecommerce_${new Date().toISOString().slice(0, 10)}.pdf`;
      triggerBlobDownload(res.blob, defaultName, res.filename);
      setGenState({
        loading: false,
        format: null,
        progressMsg: null,
        successMsg:
          lang === 'fr'
            ? `Rapport PDF généré avec succès (${res.filename || defaultName})`
            : `PDF report generated successfully (${res.filename || defaultName})`,
        errorMsg: null,
      });
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      setGenState({
        loading: false,
        format: null,
        progressMsg: null,
        successMsg: null,
        errorMsg: `${copy.reportError} (${msg})`,
      });
    }
  };

  const handleGenerateExcel = async () => {
    setGenState({
      loading: true,
      format: 'excel',
      progressMsg: lang === 'fr' ? 'Génération du classeur Excel en cours (openpyxl)...' : 'Generating Excel workbook (openpyxl)...',
      successMsg: null,
      errorMsg: null,
    });
    try {
      const payload: ReportFilterPayload = {
        title: reportTitle.trim() || 'SMART E-COMMERCE INTELLIGENCE',
        period,
        source,
        category,
        sections: selectedSections,
      };
      const res = await intelligenceService.downloadReportExcel(payload, apiBaseUrl);
      const defaultName = `rapport_ecommerce_${new Date().toISOString().slice(0, 10)}.xlsx`;
      triggerBlobDownload(res.blob, defaultName, res.filename);
      setGenState({
        loading: false,
        format: null,
        progressMsg: null,
        successMsg:
          lang === 'fr'
            ? `Classeur Excel généré avec succès (${res.filename || defaultName})`
            : `Excel workbook generated successfully (${res.filename || defaultName})`,
        errorMsg: null,
      });
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      setGenState({
        loading: false,
        format: null,
        progressMsg: null,
        successMsg: null,
        errorMsg: `${copy.reportError} (${msg})`,
      });
    }
  };

  const handleGenerateBoth = async () => {
    setGenState({
      loading: true,
      format: 'both',
      progressMsg: lang === 'fr' ? 'Génération conjointe PDF & Excel en cours...' : 'Generating both PDF and Excel reports...',
      successMsg: null,
      errorMsg: null,
    });
    try {
      const payload: ReportFilterPayload = {
        title: reportTitle.trim() || 'SMART E-COMMERCE INTELLIGENCE',
        period,
        source,
        category,
        sections: selectedSections,
      };
      const [resPdf, resExcel] = await Promise.all([
        intelligenceService.downloadReportPdf(payload, apiBaseUrl),
        intelligenceService.downloadReportExcel(payload, apiBaseUrl),
      ]);
      const dateTag = new Date().toISOString().slice(0, 10);
      triggerBlobDownload(resPdf.blob, `rapport_ecommerce_${dateTag}.pdf`, resPdf.filename);
      setTimeout(() => {
        triggerBlobDownload(resExcel.blob, `rapport_ecommerce_${dateTag}.xlsx`, resExcel.filename);
      }, 500);

      setGenState({
        loading: false,
        format: null,
        progressMsg: null,
        successMsg:
          lang === 'fr'
            ? 'Rapports PDF et Excel générés et téléchargés avec succès !'
            : 'Both PDF and Excel reports generated and downloaded successfully!',
        errorMsg: null,
      });
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      setGenState({
        loading: false,
        format: null,
        progressMsg: null,
        successMsg: null,
        errorMsg: `${copy.reportError} (${msg})`,
      });
    }
  };

  // Téléchargements existants CSV / JSON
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
        'SKU', 'Modèle', 'Produit', 'Marque', 'Catégorie', 'Plateforme',
        'Vendeur', 'Prix', 'Devise', 'Note', 'Avis', 'Source',
        'URL Source', 'Statut Vérification', 'Date',
      ],
      data.products.map((p) => [
        p.sku, p.modelRef, p.name, p.brand, p.category, p.platform,
        p.seller, p.currentPrice ?? '', p.currency ?? 'Non disponible', p.rating ?? '',
        p.reviewCount, p.source ?? '', p.sourceUrl ?? '',
        p.verificationStatus ?? '', p.collectedAt,
      ])
    );
    setLastExportMsg(filename);
  };

  const exportCompetitorsCsv = () => {
    if (data.competitors.length === 0) return;
    const filename = 'analyse_concurrents_live.csv';
    exportRowsToCsv(
      filename,
      ['Vendeur', 'Plateforme', 'Produits', 'Prix Moyen', 'Devise', 'Indice Marché', 'Note Moyenne', 'Positionnement'],
      data.competitors.map((c) => [
        c.sellerName, c.platform, c.productsTracked, c.avgPriceMad ?? '',
        c.currency ?? 'Non disponible', c.priceIndexVsMarket ?? '', c.avgRating ?? '', c.positioning,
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

      {/* ========================================================================= */}
      {/* SECTION PRINCIPALE : GÉNÉRER UN RAPPORT PROFESSIONNEL */}
      {/* ========================================================================= */}
      <Card className="border-2 border-[#6366F1]/30 bg-gradient-to-br from-[var(--surface)] to-[var(--surface)]/90 shadow-md">
        <CardHeader className="border-b border-[var(--border-subtle)] pb-5">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2.5">
                <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#6366F1]/10 text-[#6366F1]">
                  <Sparkles className="h-5 w-5" />
                </div>
                <CardTitle className="text-lg font-bold">
                  {copy.generateProReport}
                </CardTitle>
              </div>
              <CardDescription className="mt-1">
                {copy.generateProReportSubtitle}
              </CardDescription>
            </div>

            {/* Badges statut REAL DATA */}
            <div className="flex items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-[#10B981]/10 px-3 py-1 text-xs font-semibold text-[#10B981] border border-[#10B981]/20">
                <CheckCircle2 className="h-3.5 w-3.5" />
                {lang === 'fr' ? '100% Données Réelles Neon' : '100% Real Neon Data'}
              </span>
            </div>
          </div>
        </CardHeader>

        <CardContent className="space-y-6 pt-5">
          {/* Notification de progression ou résultat */}
          {genState.progressMsg && (
            <div className="flex items-center gap-2.5 rounded-xl bg-[#6366F1]/10 border border-[#6366F1]/30 p-3.5 text-xs text-[#6366F1] font-medium">
              <Loader2 className="h-4 w-4 animate-spin shrink-0" />
              <span>{genState.progressMsg}</span>
            </div>
          )}

          {genState.successMsg && (
            <div className="flex items-center gap-2.5 rounded-xl bg-[#10B981]/10 border border-[#10B981]/30 p-3.5 text-xs text-[#10B981] font-medium">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>{genState.successMsg}</span>
            </div>
          )}

          {genState.errorMsg && (
            <div className="flex items-center gap-2.5 rounded-xl bg-[#EF4444]/10 border border-[#EF4444]/30 p-3.5 text-xs text-[#EF4444] font-medium">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{genState.errorMsg}</span>
            </div>
          )}

          {/* Formulaire de configuration du rapport */}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
            {/* Titre personnalisé */}
            <div className="lg:col-span-2 space-y-1.5">
              <label className="text-xs font-semibold text-[var(--text-secondary)]">
                {copy.reportTitleLabel}
              </label>
              <input
                type="text"
                value={reportTitle}
                onChange={(e) => setReportTitle(e.target.value)}
                placeholder="SMART E-COMMERCE INTELLIGENCE"
                className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--surface-input)] px-3 py-2 text-sm text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:ring-2 focus:ring-[#6366F1]/40"
              />
            </div>

            {/* Sélecteur de période */}
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-[var(--text-secondary)]">
                {copy.periodLabel}
              </label>
              <select
                value={period}
                onChange={(e) => setPeriod(e.target.value as 'all' | '7d' | '30d' | '90d')}
                className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--surface-input)] px-3 py-2 text-sm text-[var(--text-primary)] focus:outline-none focus:ring-2 focus:ring-[#6366F1]/40"
              >
                <option value="all">{lang === 'fr' ? 'Toutes les dates (Complet)' : 'All dates (Complete)'}</option>
                <option value="7d">{lang === 'fr' ? '7 derniers jours' : 'Last 7 days'}</option>
                <option value="30d">{lang === 'fr' ? '30 derniers jours' : 'Last 30 days'}</option>
                <option value="90d">{lang === 'fr' ? '90 derniers jours' : 'Last 90 days'}</option>
              </select>
            </div>

            {/* Sélecteur de source */}
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-[var(--text-secondary)]">
                {lang === 'fr' ? 'Source des données' : 'Data Source'}
              </label>
              <select
                value={source}
                onChange={(e) => setSource(e.target.value)}
                className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--surface-input)] px-3 py-2 text-sm text-[var(--text-primary)] focus:outline-none focus:ring-2 focus:ring-[#6366F1]/40"
              >
                <option value="all">{copy.filterAllSources}</option>
                {sourcesList.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>

            {/* Sélecteur de catégorie */}
            <div className="lg:col-span-2 space-y-1.5">
              <label className="text-xs font-semibold text-[var(--text-secondary)]">
                {lang === 'fr' ? 'Catégorie de produits' : 'Product Category'}
              </label>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--surface-input)] px-3 py-2 text-sm text-[var(--text-primary)] focus:outline-none focus:ring-2 focus:ring-[#6366F1]/40"
              >
                <option value="all">{copy.filterAllCategories}</option>
                {categoriesList.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Sections à inclure (Checkboxes modernes) */}
          <div className="space-y-2 pt-2 border-t border-[var(--border-subtle)]">
            <div className="flex items-center justify-between">
              <label className="text-xs font-semibold text-[var(--text-secondary)]">
                {copy.sectionsToInclude}
              </label>
              <button
                type="button"
                onClick={() =>
                  setSelectedSections(
                    selectedSections.length === ALL_SECTIONS.length
                      ? [ALL_SECTIONS[0].id]
                      : ALL_SECTIONS.map((s) => s.id)
                  )
                }
                className="text-xs text-[#6366F1] hover:underline"
              >
                {selectedSections.length === ALL_SECTIONS.length
                  ? lang === 'fr' ? 'Désélectionner tout' : 'Deselect all'
                  : lang === 'fr' ? 'Sélectionner tout' : 'Select all'}
              </button>
            </div>

            <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5">
              {ALL_SECTIONS.map((sec) => {
                const isChecked = selectedSections.includes(sec.id);
                return (
                  <label
                    key={sec.id}
                    className={`flex items-center gap-2 rounded-lg border p-2 text-xs cursor-pointer transition-colors ${
                      isChecked
                        ? 'border-[#6366F1] bg-[#6366F1]/5 font-medium text-[var(--text-primary)]'
                        : 'border-[var(--border-subtle)] text-[var(--text-muted)] hover:bg-[var(--surface-hover)]'
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={isChecked}
                      onChange={() => toggleSection(sec.id)}
                      className="rounded border-[var(--border-subtle)] text-[#6366F1] focus:ring-[#6366F1]"
                    />
                    <span className="truncate">{lang === 'fr' ? sec.labelFr : sec.labelEn}</span>
                  </label>
                );
              })}
            </div>
          </div>

          {/* Aperçu synthétique du contenu à exporter */}
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--surface-input)]/50 p-4 space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-bold text-[var(--text-secondary)] uppercase tracking-wider">
                <FileCheck2 className="h-4 w-4 text-[#6366F1]" />
                <span>{copy.previewBeforeGen}</span>
              </div>
              {previewLoading && <Loader2 className="h-3.5 w-3.5 animate-spin text-[#6366F1]" />}
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2 text-center">
              <div className="rounded-lg bg-[var(--surface)] p-2.5 border border-[var(--border-subtle)]">
                <div className="text-[10px] text-[var(--text-muted)] uppercase font-medium">
                  {lang === 'fr' ? 'Produits' : 'Products'}
                </div>
                <div className="text-base font-bold text-[#6366F1] mt-0.5">
                  {previewData?.total_products ?? data.products.length}
                </div>
              </div>

              <div className="rounded-lg bg-[var(--surface)] p-2.5 border border-[var(--border-subtle)]">
                <div className="text-[10px] text-[var(--text-muted)] uppercase font-medium">
                  {lang === 'fr' ? 'Relevés Prix' : 'Price Snapshots'}
                </div>
                <div className="text-base font-bold text-[#10B981] mt-0.5">
                  {previewData?.total_prices ?? data.products.length}
                </div>
              </div>

              <div className="rounded-lg bg-[var(--surface)] p-2.5 border border-[var(--border-subtle)]">
                <div className="text-[10px] text-[var(--text-muted)] uppercase font-medium">
                  {lang === 'fr' ? 'Avis Réels' : 'Reviews'}
                </div>
                <div className="text-base font-bold text-[#D97706] mt-0.5">
                  {previewData?.total_reviews ?? data.reviews.length}
                </div>
              </div>

              <div className="rounded-lg bg-[var(--surface)] p-2.5 border border-[var(--border-subtle)]">
                <div className="text-[10px] text-[var(--text-muted)] uppercase font-medium">
                  {lang === 'fr' ? 'Vendeurs' : 'Sellers'}
                </div>
                <div className="text-base font-bold text-[var(--text-primary)] mt-0.5">
                  {previewData?.total_sellers ?? data.competitors.length}
                </div>
              </div>

              <div className="rounded-lg bg-[var(--surface)] p-2.5 border border-[var(--border-subtle)]">
                <div className="text-[10px] text-[var(--text-muted)] uppercase font-medium">
                  {lang === 'fr' ? 'Sources' : 'Sources'}
                </div>
                <div className="text-base font-bold text-[#06B6D4] mt-0.5">
                  {previewData?.active_sources ?? sourcesList.length}
                </div>
              </div>

              <div className="rounded-lg bg-[var(--surface)] p-2.5 border border-[var(--border-subtle)]">
                <div className="text-[10px] text-[var(--text-muted)] uppercase font-medium">
                  {lang === 'fr' ? 'Sections' : 'Sections'}
                </div>
                <div className="text-base font-bold text-[var(--text-secondary)] mt-0.5">
                  {selectedSections.length} / 7
                </div>
              </div>
            </div>

            {/* Échantillon des 3 premiers produits qui seront dans le rapport */}
            {previewData?.sample_products && previewData.sample_products.length > 0 && (
              <div className="pt-2">
                <div className="text-[11px] font-medium text-[var(--text-muted)] mb-1.5">
                  {lang === 'fr'
                    ? 'Aperçu d’échantillons réels inclus :'
                    : 'Sample verified records included:'}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {previewData.sample_products.slice(0, 3).map((p) => (
                    <span
                      key={p.id}
                      className="inline-flex items-center gap-1 rounded bg-[var(--surface)] px-2 py-1 text-[11px] border border-[var(--border-subtle)] text-[var(--text-secondary)]"
                    >
                      <span className="font-semibold text-[var(--text-primary)] truncate max-w-[150px]">
                        {p.name}
                      </span>
                      <span>·</span>
                      <span className="font-mono text-[#10B981]">
                        {p.price !== null ? `${p.price} ${p.currency}` : 'N/A'}
                      </span>
                    </span>
                  ))}
                  {previewData.total_products > 3 && (
                    <span className="inline-flex items-center rounded px-2 py-1 text-[11px] text-[var(--text-muted)]">
                      +{previewData.total_products - 3} {lang === 'fr' ? 'autres' : 'more'}
                    </span>
                  )}
                </div>
              </div>
            )}
          </div>

          {/* Boutons d'action principaux */}
          <div className="flex flex-wrap items-center gap-3 pt-2">
            <Button
              variant="primary"
              size="md"
              disabled={genState.loading || (previewData?.total_products ?? 0) === 0}
              onClick={handleGeneratePdf}
              className="bg-[#4F46E5] hover:bg-[#4338CA] text-white font-semibold shadow-sm"
            >
              {genState.loading && genState.format === 'pdf' ? (
                <Loader2 className="h-4 w-4 animate-spin mr-1.5" />
              ) : (
                <FileText className="h-4 w-4 mr-1.5" />
              )}
              {copy.generatePdf}
            </Button>

            <Button
              variant="secondary"
              size="md"
              disabled={genState.loading || (previewData?.total_products ?? 0) === 0}
              onClick={handleGenerateExcel}
              className="bg-[#059669] hover:bg-[#047857] text-white font-semibold shadow-sm border-transparent"
            >
              {genState.loading && genState.format === 'excel' ? (
                <Loader2 className="h-4 w-4 animate-spin mr-1.5" />
              ) : (
                <FileSpreadsheet className="h-4 w-4 mr-1.5" />
              )}
              {copy.generateExcel}
            </Button>

            <Button
              variant="outline"
              size="md"
              disabled={genState.loading || (previewData?.total_products ?? 0) === 0}
              onClick={handleGenerateBoth}
              className="border-[#6366F1]/50 text-[#6366F1] hover:bg-[#6366F1]/10 font-semibold"
            >
              {genState.loading && genState.format === 'both' ? (
                <Loader2 className="h-4 w-4 animate-spin mr-1.5" />
              ) : (
                <Layers className="h-4 w-4 mr-1.5" />
              )}
              {copy.generateBoth}
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* Message de succès des anciens exports si applicable */}
      {lastExportMsg && (
        <div className="rounded-xl bg-[#10B981]/10 border border-[#10B981]/30 px-4 py-3 text-xs text-[#10B981] font-medium flex items-center gap-2">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>
            {lang === 'fr'
              ? `Export généré avec succès : ${lastExportMsg}`
              : `Export generated successfully: ${lastExportMsg}`}
          </span>
        </div>
      )}

      {/* ========================================================================= */}
      {/* EXPORTS RAW CSV & JSON (CONSERVÉS DE L'ANCIENNE VERSION) */}
      {/* ========================================================================= */}
      <div className="space-y-3 pt-2">
        <h3 className="text-sm font-bold text-[var(--text-secondary)] uppercase tracking-wider">
          {lang === 'fr' ? 'Exports Bruts Données (CSV / JSON)' : 'Raw Data Exports (CSV / JSON)'}
        </h3>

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
      </div>

      {/* Tableau Aperçu Synthèse Exportable */}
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
                        {p.currentPrice !== null
                          ? formatCurrency(p.currentPrice, currency, p.currency ?? 'MAD')
                          : '—'}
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
