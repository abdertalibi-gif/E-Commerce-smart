import { useMemo, useState } from 'react';
import { ExternalLink, LayoutGrid, List, Search, Sparkles, Star } from 'lucide-react';
import type { Currency, Language, Product } from '../types';
import { formatCurrency, formatDateShort, formatPercent, safeExternalUrl } from '../lib/utils';
import { getUiCopy } from '../lib/i18n';
import { useAsyncData } from '../hooks/useAsyncData';
import { intelligenceService } from '../services/intelligenceService';
import { Input, Select } from '../components/ui/input';
import { Button } from '../components/ui/button';
import { SegmentedTabs } from '../components/ui/controls';
import { ProductThumbnail } from '../components/common/ProductThumbnail';
import { ProductDetailModal } from '../components/products/ProductDetailModal';
import { ExtractProductModal } from '../components/scraping/ExtractProductModal';
import { LiveStatusBanner } from '../components/common/LiveStatusBanner';
import { EmptyStateView, ErrorStateView, LoadingSkeletonGrid } from '../components/common/StateViews';

interface ProductsPageProps {
  currency: Currency;
  lang: Language;
  globalSearch: string;
  apiBaseUrl: string;
}

const ITEMS_PER_PAGE = 6;

export function ProductsPage({
  currency,
  lang,
  globalSearch,
  apiBaseUrl,
}: ProductsPageProps) {
  const copy = getUiCopy(lang);
  const { data: products, loading, error, reload } = useAsyncData(
    () => intelligenceService.getProducts(apiBaseUrl),
    [apiBaseUrl]
  );

  const [localSearch, setLocalSearch] = useState('');
  const [categoryFilter, setCategoryFilter] = useState<string>('all');
  const [platformFilter, setPlatformFilter] = useState<string>('all');
  const [sortBy, setSortBy] = useState<'price-asc' | 'price-desc' | 'rating-desc'>('rating-desc');
  const [viewMode, setViewMode] = useState<'grid' | 'table'>('grid');
  const [page, setPage] = useState(1);
  const [selectedProduct, setSelectedProduct] = useState<Product | null>(null);
  const [showExtractModal, setShowExtractModal] = useState(false);

  const effectiveQuery = (localSearch || globalSearch).trim().toLowerCase();

  const categories = useMemo(() => {
    if (!products) return [];
    return Array.from(new Set(products.map((p) => p.category)));
  }, [products]);

  const platforms = useMemo(() => {
    if (!products) return [];
    return Array.from(new Set(products.map((p) => p.platform)));
  }, [products]);

  const filtered = useMemo(() => {
    if (!products) return [];
    const list = products.filter((p) => {
      const matchesQuery =
        !effectiveQuery ||
        p.name.toLowerCase().includes(effectiveQuery) ||
        p.brand.toLowerCase().includes(effectiveQuery) ||
        p.sku.toLowerCase().includes(effectiveQuery) ||
        p.seller.toLowerCase().includes(effectiveQuery);
      const matchesCat = categoryFilter === 'all' || p.category === categoryFilter;
      const matchesPlat = platformFilter === 'all' || p.platform === platformFilter;
      return matchesQuery && matchesCat && matchesPlat;
    });

    return [...list].sort((a, b) => {
      // Products without an observed price are always sorted last, and currencies are isolated.
      if (sortBy === 'price-asc') {
        if (a.currentPrice === null && b.currentPrice === null) return 0;
        if (a.currentPrice === null) return 1;
        if (b.currentPrice === null) return -1;
        const currCmp = (a.currency ?? 'ZZZ').localeCompare(b.currency ?? 'ZZZ');
        return currCmp !== 0 ? currCmp : a.currentPrice - b.currentPrice;
      }
      if (sortBy === 'price-desc') {
        if (a.currentPrice === null && b.currentPrice === null) return 0;
        if (a.currentPrice === null) return 1;
        if (b.currentPrice === null) return -1;
        const currCmp = (a.currency ?? 'ZZZ').localeCompare(b.currency ?? 'ZZZ');
        return currCmp !== 0 ? currCmp : b.currentPrice - a.currentPrice;
      }
      return (b.rating ?? -1) - (a.rating ?? -1);
    });
  }, [products, effectiveQuery, categoryFilter, platformFilter, sortBy]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / ITEMS_PER_PAGE));
  const safePage = Math.min(page, totalPages);
  const paginated = filtered.slice((safePage - 1) * ITEMS_PER_PAGE, safePage * ITEMS_PER_PAGE);

  const resetAll = () => {
    setLocalSearch('');
    setCategoryFilter('all');
    setPlatformFilter('all');
    setPage(1);
  };

  if (loading) return <LoadingSkeletonGrid rows={6} />;
  if (error || !products) {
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

  const latestDate = products[0]?.collectedAt ?? null;

  return (
    <div className="space-y-5">
      <LiveStatusBanner
        lang={lang}
        lastUpdatedAt={latestDate}
      />

      {/* Filter & View Bar */}
      <div className="rounded-xl bg-[var(--bg-card)] border border-[var(--border-subtle)] p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3 flex-1 min-w-0">
          <div className="relative w-full sm:w-64">
            <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-[var(--text-muted)]" />
            <Input
              value={localSearch}
              onChange={(e) => {
                setLocalSearch(e.target.value);
                setPage(1);
              }}
              placeholder={lang === 'fr' ? 'Filtrer par nom, marque…' : 'Filter by name, brand…'}
              className="pl-9"
            />
          </div>

          <Select
            aria-label="Catégorie"
            value={categoryFilter}
            onChange={(e) => {
              setCategoryFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">{lang === 'fr' ? 'Toutes catégories' : 'All categories'}</option>
            {categories.map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </Select>

          <Select
            aria-label="Plateforme"
            value={platformFilter}
            onChange={(e) => {
              setPlatformFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">{lang === 'fr' ? 'Toutes plateformes' : 'All platforms'}</option>
            {platforms.map((plat) => (
              <option key={plat} value={plat}>
                {plat}
              </option>
            ))}
          </Select>

          <Select
            aria-label="Trier par"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
          >
            <option value="rating-desc">
              {lang === 'fr' ? 'Note : décroissante' : 'Rating: high to low'}
            </option>
            <option value="price-asc">
              {lang === 'fr' ? 'Prix : croissant' : 'Price: low to high'}
            </option>
            <option value="price-desc">
              {lang === 'fr' ? 'Prix : décroissant' : 'Price: high to low'}
            </option>
          </Select>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <Button
            variant="outline"
            size="sm"
            onClick={() => setShowExtractModal(true)}
            className="border-[#6366F1]/40 text-[#6366F1] hover:bg-[#6366F1]/10 gap-1.5"
          >
            <Sparkles className="h-3.5 w-3.5" />
            {lang === 'fr' ? 'Extraire un produit (OK)' : 'Extract product (OK)'}
          </Button>
          <SegmentedTabs
            value={viewMode}
            onChange={setViewMode}
            options={[
              { value: 'grid', label: lang === 'fr' ? 'Grille' : 'Grid' },
              { value: 'table', label: lang === 'fr' ? 'Tableau' : 'Table' },
            ]}
          />
        </div>
      </div>

      {/* Results Header */}
      <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
        <span className="tabular-nums">
          {filtered.length}{' '}
          {lang === 'fr' ? 'produits réels affichés (LIVE)' : 'real products shown (LIVE)'}
        </span>
        {(localSearch || categoryFilter !== 'all' || platformFilter !== 'all') && (
          <button
            type="button"
            onClick={resetAll}
            className="text-[#6366F1] hover:underline font-medium cursor-pointer"
          >
            {copy.resetFilters}
          </button>
        )}
      </div>

      {products.length === 0 ? (
        <EmptyStateView
          title={lang === 'fr' ? 'Aucune donnée réelle disponible' : 'No real data available'}
          description={
            lang === 'fr'
              ? 'Source : /api/v1/products · Dernière collecte : aucune. Lancez une collecte autorisée depuis Sources de Données.'
              : 'Source: /api/v1/products · Last updated: none. Trigger an authorized collection from Data Sources.'
          }
          actionLabel={copy.retry}
          onAction={reload}
        />
      ) : filtered.length === 0 ? (
        <EmptyStateView
          title={copy.emptyTitle}
          description={copy.emptyDesc}
          actionLabel={copy.resetFilters}
          onAction={resetAll}
        />
      ) : viewMode === 'grid' ? (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5">
          {paginated.map((prod) => {
            const pct =
              prod.currentPrice !== null && prod.previousPrice && prod.previousPrice > 0
                ? ((prod.currentPrice - prod.previousPrice) / prod.previousPrice) * 100
                : null;
            const sourceCurrency = prod.currency;
            const externalUrl = safeExternalUrl(prod.sourceUrl);

            return (
              <article
                key={prod.id}
                className="rounded-xl bg-[var(--bg-card)] border border-[var(--border-subtle)] overflow-hidden flex flex-col justify-between transition-colors duration-150 hover:border-[var(--border-strong)]"
              >
                <div>
                  <div className="aspect-[16/10] w-full overflow-hidden border-b border-[var(--border-subtle)] bg-[var(--bg-app)]">
                    <ProductThumbnail
                      imageUrl={prod.imageUrl}
                      alt={prod.name}
                      fallbackIcon={prod.fallbackIcon}
                      className="w-full h-full"
                    />
                  </div>
                  <div className="p-5">
                    <div className="text-xs text-[var(--text-secondary)] flex items-center gap-1.5 truncate">
                      <span className="font-semibold text-[var(--text-primary)]">{prod.platform}</span>
                      <span aria-hidden="true">·</span>
                      <span>{prod.category}</span>
                      <span aria-hidden="true">·</span>
                      <span>{prod.brand}</span>
                    </div>

                    <h3 className="font-display text-base font-semibold text-[var(--text-primary)] mt-1.5 line-clamp-2">
                      {prod.name}
                    </h3>

                    <div className="mt-3 flex items-baseline justify-between gap-2">
                      <div>
                        <span className="font-mono text-xl font-semibold text-[var(--text-primary)] tabular-nums">
                          {prod.currentPrice !== null
                            ? formatCurrency(prod.currentPrice, currency, sourceCurrency)
                            : lang === 'fr'
                              ? 'Données indisponibles'
                              : 'Data unavailable'}
                        </span>
                        {prod.previousPrice && pct !== null && (
                          <span className="ml-2 text-xs font-mono text-[#10B981] tabular-nums">
                            {formatPercent(pct)}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1 text-xs font-mono text-[var(--text-primary)] tabular-nums">
                        <Star className="h-3.5 w-3.5 text-[#F59E0B] fill-[#F59E0B]" />
                        <span>{prod.rating !== null ? prod.rating.toFixed(1) : 'Non disponible'}</span>
                        <span className="text-[var(--text-muted)]">({prod.reviewCount})</span>
                      </div>
                    </div>

                    <div className="mt-3 pt-3 border-t border-[var(--border-subtle)] text-xs text-[var(--text-muted)] flex items-center justify-between gap-2">
                      <span className="truncate">
                        {prod.seller}
                        {prod.verificationStatus ? ` · ${prod.verificationStatus}` : ''}
                      </span>
                      <div className="flex items-center gap-2 shrink-0">
                        {externalUrl && (
                          <a
                            href={externalUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-0.5 text-[#6366F1] hover:underline"
                            title={externalUrl}
                          >
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                        <span className="font-mono">{formatDateShort(prod.collectedAt, lang)}</span>
                      </div>
                    </div>
                  </div>
                </div>

                <div className="px-5 pb-4">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setSelectedProduct(prod)}
                    className="w-full"
                  >
                    {lang === 'fr' ? 'Voir fiche détaillée' : 'Inspect product details'}
                  </Button>
                </div>
              </article>
            );
          })}
        </div>
      ) : (
        <div className="rounded-xl bg-[var(--bg-card)] border border-[var(--border-subtle)] overflow-x-auto">
          <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b border-[var(--border-subtle)] text-xs text-[var(--text-secondary)]">
                <th className="py-3 px-4 font-medium">
                  {lang === 'fr' ? 'Produit' : 'Product'}
                </th>
                <th className="py-3 px-4 font-medium">
                  {lang === 'fr' ? 'Catégorie' : 'Category'}
                </th>
                <th className="py-3 px-4 font-medium">
                  {lang === 'fr' ? 'Source / Vendeur' : 'Platform / Seller'}
                </th>
                <th className="py-3 px-4 font-medium text-right">
                  {lang === 'fr' ? 'Prix actuel' : 'Current price'}
                </th>
                <th className="py-3 px-4 font-medium text-right">
                  {lang === 'fr' ? 'Précédent' : 'Previous'}
                </th>
                <th className="py-3 px-4 font-medium text-right">
                  {lang === 'fr' ? 'Note' : 'Rating'}
                </th>
                <th className="py-3 px-4 font-medium text-right">
                  {lang === 'fr' ? 'Collecte' : 'Collected'}
                </th>
                <th className="py-3 px-4 font-medium text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {paginated.map((prod) => {
                const sourceCurrency = prod.currency;
                const externalUrl = safeExternalUrl(prod.sourceUrl);
                return (
                  <tr key={prod.id} className="hover:bg-[var(--bg-muted)]/50 transition-colors">
                    <td className="py-3 px-4">
                      <div className="flex items-center gap-3 min-w-[220px]">
                        <div className="h-10 w-12 rounded-md overflow-hidden border border-[var(--border-subtle)] shrink-0">
                          <ProductThumbnail
                            imageUrl={prod.imageUrl}
                            alt={prod.name}
                            fallbackIcon={prod.fallbackIcon}
                            className="w-full h-full"
                          />
                        </div>
                        <div className="min-w-0">
                          <div className="font-medium text-[var(--text-primary)] truncate max-w-xs">
                            {prod.name}
                          </div>
                          <div className="text-xs text-[var(--text-muted)]">
                            {prod.brand} · {prod.sku}
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="py-3 px-4 text-xs text-[var(--text-secondary)] whitespace-nowrap">
                      {prod.category}
                    </td>
                    <td className="py-3 px-4 text-xs">
                      <div className="font-medium text-[var(--text-primary)] flex items-center gap-1.5">
                        <span>{prod.platform}</span>
                        {externalUrl && (
                          <a
                            href={externalUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-[#6366F1] hover:underline"
                          >
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </div>
                      <div className="text-[var(--text-muted)] truncate max-w-[140px]">
                        {prod.seller}
                      </div>
                    </td>
                    <td className="py-3 px-4 text-right font-mono font-semibold tabular-nums whitespace-nowrap">
                      {prod.currentPrice !== null
                        ? formatCurrency(prod.currentPrice, currency, sourceCurrency)
                        : 'Non disponible'}
                    </td>
                    <td className="py-3 px-4 text-right font-mono text-xs text-[var(--text-muted)] tabular-nums whitespace-nowrap">
                      {prod.previousPrice
                        ? formatCurrency(prod.previousPrice, currency, sourceCurrency)
                        : 'Non disponible'}
                    </td>
                    <td className="py-3 px-4 text-right font-mono text-xs tabular-nums whitespace-nowrap">
                      {prod.rating !== null ? prod.rating.toFixed(1) : 'Non disponible'} ({prod.reviewCount})
                    </td>
                    <td className="py-3 px-4 text-right font-mono text-xs text-[var(--text-muted)] whitespace-nowrap">
                      {formatDateShort(prod.collectedAt, lang)}
                    </td>
                    <td className="py-3 px-4 text-right whitespace-nowrap">
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => setSelectedProduct(prod)}
                      >
                        {lang === 'fr' ? 'Détails' : 'Details'}
                      </Button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex items-center justify-between pt-2">
          <div className="text-xs text-[var(--text-muted)] tabular-nums flex items-center gap-2">
            {viewMode === 'grid' ? <LayoutGrid className="h-3.5 w-3.5" /> : <List className="h-3.5 w-3.5" />}
            <span>
              Page {safePage} / {totalPages}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={safePage <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              {lang === 'fr' ? 'Précédent' : 'Previous'}
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={safePage >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            >
              {lang === 'fr' ? 'Suivant' : 'Next'}
            </Button>
          </div>
        </div>
      )}

      <ProductDetailModal
        product={selectedProduct}
        onClose={() => setSelectedProduct(null)}
        currency={currency}
        lang={lang}
        apiBaseUrl={apiBaseUrl}
      />

      <ExtractProductModal
        isOpen={showExtractModal}
        onClose={() => {
          setShowExtractModal(false);
          reload();
        }}
        lang={lang}
        apiBaseUrl={apiBaseUrl}
        onProductExtracted={() => {
          reload();
        }}
      />
    </div>
  );
}
