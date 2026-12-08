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
}

export function MarketCompetitionChart({
  comparisons,
  currency,
  sourceCurrency,
  height = 290,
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
        className="w-full flex items-center justify-center text-xs text-[var(--text-muted)]"
        style={{ height }}
      >
        Aucune comparaison disponible.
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
