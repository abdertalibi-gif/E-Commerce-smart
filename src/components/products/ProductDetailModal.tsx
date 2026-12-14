import { useEffect, useState } from 'react';
import { ExternalLink, Star } from 'lucide-react';
import type { Currency, Language, LatestPriceInfo, PriceHistoryPoint, Product } from '../../types';
import { formatCurrency, formatDateShort, formatPercent, safeExternalUrl } from '../../lib/utils';
import { intelligenceService } from '../../services/intelligenceService';
import { ModalDialog } from '../ui/dialog';
import { ProductThumbnail } from '../common/ProductThumbnail';
import { PriceEvolutionChart } from '../charts/PriceEvolutionChart';

interface ProductDetailModalProps {
  product: Product | null;
  onClose: () => void;
  currency: Currency;
  lang: Language;
  apiBaseUrl: string;
}

export function ProductDetailModal({
  product,
  onClose,
  currency,
  lang,
  apiBaseUrl,
}: ProductDetailModalProps) {
  const [liveHistory, setLiveHistory] = useState<PriceHistoryPoint[] | null>(null);
  const [latestInfo, setLatestInfo] = useState<LatestPriceInfo | null>(null);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    if (!product) {
      setLiveHistory(null);
      setLatestInfo(null);
      setHistoryError(null);
      return;
    }
    setLoadingHistory(true);
    setHistoryError(null);
    Promise.all([
      intelligenceService.getProductPriceHistory(product.id, apiBaseUrl),
      intelligenceService.getLatestPrice(product.id, apiBaseUrl).catch(() => null),
    ])
      .then(([pts, latest]) => {
        if (!cancelled) {
          setLiveHistory(pts);
          setLatestInfo(latest);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setLiveHistory([]);
          setHistoryError(
            err instanceof Error
              ? err.message
              : lang === 'fr'
                ? 'Impossible de charger l’historique réel.'
                : 'Unable to load real price history.'
          );
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingHistory(false);
      });
    return () => {
      cancelled = true;
    };
  }, [product, apiBaseUrl, lang]);

  if (!product) return null;

  const sourceCurrency = latestInfo?.currency ?? product.currency ?? 'MAD';
  const effectiveCurrent = latestInfo?.currentPrice ?? product.currentPrice;
  const effectivePrevious = latestInfo?.previousPrice ?? product.previousPrice ?? null;
  const effectiveAbsVar =
    latestInfo?.variationAmount ??
    (effectiveCurrent !== null && effectivePrevious !== null
      ? effectiveCurrent - effectivePrevious
      : null);
  const chartHistory = liveHistory ?? [];
  const verifiedUrl = safeExternalUrl(latestInfo?.sourceUrl ?? product.sourceUrl);

  const deltaPct =
    latestInfo?.variationPct ??
    (effectiveCurrent !== null && effectivePrevious && effectivePrevious > 0
      ? ((effectiveCurrent - effectivePrevious) / effectivePrevious) * 100
      : null);

  const availabilityLabel =
    product.availability === 'in_stock'
      ? lang === 'fr'
        ? 'En stock'
        : 'In stock'
      : product.availability === 'low_stock'
        ? lang === 'fr'
          ? 'Stock faible'
          : 'Low stock'
        : product.availability === 'out_of_stock'
          ? lang === 'fr'
            ? 'Rupture'
            : 'Out of stock'
          : lang === 'fr'
            ? 'Non vérifiée'
            : 'Unverified';

  return (
    <ModalDialog
      open={Boolean(product)}
      onClose={onClose}
      title={product.name}
      subtitle={`${product.brand} · ${product.category} · SKU ${product.sku} · LIVE`}
    >
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        <div className="rounded-xl overflow-hidden border border-[var(--border-subtle)] bg-[var(--bg-app)] aspect-[4/3] md:aspect-auto md:h-52">
          <ProductThumbnail
            imageUrl={product.imageUrl}
            alt={product.name}
            fallbackIcon={product.fallbackIcon}
            className="w-full h-full"
          />
        </div>

        <div className="md:col-span-2 flex flex-col justify-between gap-4">
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
            <div>
              <div className="text-xs text-[var(--text-secondary)]">
                {lang === 'fr' ? 'Prix actuel' : 'Current price'}
              </div>
              <div className="font-mono text-xl font-semibold text-[var(--text-primary)] tabular-nums mt-0.5">
                {effectiveCurrent !== null && effectiveCurrent > 0
                  ? formatCurrency(effectiveCurrent, currency, sourceCurrency)
                  : lang === 'fr'
                    ? 'Données indisponibles'
                    : 'Data unavailable'}
              </div>
              {effectivePrevious !== null && deltaPct !== null && (
                <div className="text-xs font-mono text-[var(--text-muted)] tabular-nums mt-0.5">
                  {lang === 'fr' ? 'Préc. ' : 'Prev. '}
                  {formatCurrency(effectivePrevious, currency, sourceCurrency)} (
                  {effectiveAbsVar !== null ? `${effectiveAbsVar >= 0 ? '+' : ''}${effectiveAbsVar.toFixed(2)} ${sourceCurrency} · ` : ''}
                  {formatPercent(deltaPct)})
                </div>
              )}
            </div>

            <div>
              <div className="text-xs text-[var(--text-secondary)]">
                {lang === 'fr' ? 'Note & Avis' : 'Rating & Reviews'}
              </div>
              <div className="flex items-center gap-1.5 mt-0.5 font-mono text-lg font-semibold text-[var(--text-primary)] tabular-nums">
                <Star className="h-4 w-4 text-[#F59E0B] fill-[#F59E0B]" />
                <span>{product.rating !== null ? product.rating.toFixed(1) : '—'}</span>
              </div>
              <div className="text-xs text-[var(--text-muted)] tabular-nums">
                {product.reviewCount} {lang === 'fr' ? 'avis réels' : 'real reviews'}
              </div>
            </div>

            <div>
              <div className="text-xs text-[var(--text-secondary)]">
                {lang === 'fr' ? 'Source & Vendeur' : 'Source & Seller'}
              </div>
              <div className="text-sm font-semibold text-[var(--text-primary)] mt-0.5">
                {product.platform}
              </div>
              <div className="text-xs text-[var(--text-muted)] truncate">{product.seller}</div>
            </div>
          </div>

          <div className="pt-3 border-t border-[var(--border-subtle)] grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <div>
              <span className="text-[var(--text-muted)]">
                {lang === 'fr' ? 'Référence modèle :' : 'Model ref:'}{' '}
              </span>
              <span className="font-mono text-[var(--text-primary)]">{product.modelRef}</span>
            </div>
            <div>
              <span className="text-[var(--text-muted)]">
                {lang === 'fr' ? 'Disponibilité :' : 'Availability:'}{' '}
              </span>
              <span className="font-medium text-[var(--text-primary)]">{availabilityLabel}</span>
            </div>
            <div>
              <span className="text-[var(--text-muted)]">
                {lang === 'fr' ? 'Vérification :' : 'Verification:'}{' '}
              </span>
              <span className="font-mono text-[#10B981]">
                {product.verificationStatus ?? 'verified'} ({sourceCurrency})
              </span>
            </div>
            <div className="truncate">
              <span className="text-[var(--text-muted)]">Source : </span>
              {verifiedUrl ? (
                <a
                  href={verifiedUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-[#6366F1] hover:underline font-mono"
                >
                  {product.source ?? product.platform}
                  <ExternalLink className="h-3 w-3 shrink-0" />
                </a>
              ) : (
                <span className="font-mono text-[var(--text-secondary)]">
                  {product.source ?? product.platform}
                </span>
              )}
            </div>
            {product.specs.length > 0 && (
              <div className="sm:col-span-2">
                <span className="text-[var(--text-muted)]">
                  {lang === 'fr' ? 'Caractéristiques :' : 'Specifications:'}{' '}
                </span>
                <span className="text-[var(--text-primary)]">{product.specs.join(' · ')}</span>
              </div>
            )}
            <div className="sm:col-span-2 flex flex-wrap gap-x-6 gap-y-1">
              <div>
                <span className="text-[var(--text-muted)]">
                  {lang === 'fr' ? 'Dernière vérification :' : 'Last checked:'}{' '}
                </span>
                <span className="font-mono text-[var(--text-secondary)]">
                  {formatDateShort(latestInfo?.lastCheckedAt ?? product.collectedAt, lang)}
                </span>
              </div>
              <div>
                <span className="text-[var(--text-muted)]">
                  {lang === 'fr' ? 'Dernier changement :' : 'Last changed:'}{' '}
                </span>
                <span className="font-mono text-[var(--text-secondary)]">
                  {(latestInfo?.lastChangedAt ?? product.collectedAt)
                    ? formatDateShort(latestInfo?.lastChangedAt ?? product.collectedAt, lang)
                    : 'Non disponible'}
                </span>
              </div>
              {latestInfo?.isStale && (
                <span className="px-1.5 py-0.5 rounded border text-[10px] font-mono font-semibold bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/30">
                  STALE
                </span>
              )}
            </div>
          </div>
        </div>
      </div>

      <div className="mt-6 pt-5 border-t border-[var(--border-subtle)]">
        <h4 className="font-display text-sm font-semibold text-[var(--text-primary)] mb-3">
          {lang === 'fr'
            ? 'Historique multi-vendeurs (Données réelles)'
            : 'Cross-seller price history (Real data)'}
        </h4>
        {loadingHistory ? (
          <div className="h-[240px] flex items-center justify-center text-xs text-[var(--text-muted)]">
            {lang === 'fr' ? 'Chargement de l’historique SQL…' : 'Loading SQL price history…'}
          </div>
        ) : historyError ? (
          <div className="h-[180px] flex items-center justify-center text-xs text-[#EF4444]">
            {historyError}
          </div>
        ) : (
          <PriceEvolutionChart
            data={chartHistory}
            currency={currency}
            sourceCurrency={sourceCurrency}
            height={240}
          />
        )}
      </div>
    </ModalDialog>
  );
}
