import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { Currency, PriceComparisonEntry } from '../../types';
import { formatCurrency } from '../../lib/utils';

const BAR_COLORS = ['#6366F1', '#F59E0B', '#06B6D4', '#10B981', '#EC4899'];

interface MarketCompetitionChartProps {
  comparisons: PriceComparisonEntry[];
  currency: Currency;
  sourceCurrency?: string | null;
  height?: number;
  lang?: 'fr' | 'en';
  onOpenSources?: () => void;
}

export function MarketCompetitionChart({
  comparisons,
  currency,
  sourceCurrency,
  height = 290,
  lang = 'fr',
  onOpenSources,
}: MarketCompetitionChartProps) {
  const effectiveCurrency =
    sourceCurrency ??
    (comparisons.length > 0 && comparisons.every((c) => c.currency === comparisons[0].currency)
      ? comparisons[0].currency
      : undefined);

  const filtered = effectiveCurrency
    ? comparisons.filter((c) => !c.currency || c.currency === effectiveCurrency)
    : comparisons;

  const platforms = Array.from(
    new Set(filtered.flatMap((entry) => entry.offers.map((o) => o.platform)))
  ).slice(0, 5);

  const chartData = filtered.slice(0, 8).map((entry) => {
    const row: Record<string, string | number | null> = {
      shortName: entry.productName.split(' ').slice(0, 2).join(' '),
      fullName: entry.productName,
      cheapest: entry.cheapestPlatform,
    };
    for (const plat of platforms) {
      row[plat] = entry.offers.find((o) => o.platform === plat)?.price ?? null;
    }
    return row;
  });

  if (chartData.length === 0 || platforms.length === 0) {
    return (
      <div
        className="w-full flex flex-col items-center justify-center text-center px-6 text-xs text-[var(--text-muted)] space-y-2"
        style={{ height }}
      >
        <span className="font-medium text-[var(--text-secondary)]">
          {lang === 'fr'
            ? 'Aucun SKU commun détecté entre Jumia et Amazon dans la même devise.'
            : 'No matched SKU detected between Jumia and Amazon in the same currency.'}
        </span>
        <span className="max-w-sm leading-relaxed">
          {lang === 'fr'
            ? 'Importez une page de résultats (/s?k=...), une fiche produit (/dp/ASIN) ou un export CSV/JSON Amazon dans Sources de Données pour activer la comparaison multi-plateformes.'
            : 'Import an Amazon search page (/s?k=...), product page (/dp/ASIN), or CSV/JSON export in Data Sources to enable cross-platform comparison.'}
        </span>
        {onOpenSources && (
          <button
            type="button"
            onClick={onOpenSources}
            className="text-xs font-medium text-[#6366F1] hover:underline cursor-pointer pt-1"
          >
            {lang === 'fr' ? 'Importer des données Amazon →' : 'Import Amazon data →'}
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="w-full" style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={chartData} margin={{ top: 10, right: 16, left: 4, bottom: 4 }}>
          <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" vertical={false} />
          <XAxis
            dataKey="shortName"
            stroke="var(--chart-axis)"
            tick={{ fill: 'var(--chart-axis)', fontSize: 11 }}
            axisLine={false}
            tickLine={false}
          />
          <YAxis
            stroke="var(--chart-axis)"
            tick={{ fill: 'var(--chart-axis)', fontSize: 11 }}
            axisLine={false}
            tickLine={false}
            width={78}
            tickFormatter={(val: number) => formatCurrency(val, currency, effectiveCurrency)}
          />
          <Tooltip
            contentStyle={{
              backgroundColor: 'var(--chart-tooltip-bg)',
              borderColor: 'var(--border-subtle)',
              borderRadius: '0.75rem',
              fontSize: '12px',
              color: 'var(--text-primary)',
            }}
            formatter={(value) => formatCurrency(Number(value ?? 0), currency, effectiveCurrency)}
          />
          <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '8px' }} />
          {platforms.map((plat, idx) => (
            <Bar
              key={plat}
              dataKey={plat}
              fill={BAR_COLORS[idx % BAR_COLORS.length]}
              radius={[4, 4, 0, 0]}
            />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
