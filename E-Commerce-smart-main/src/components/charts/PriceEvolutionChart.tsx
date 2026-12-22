import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { Currency, PriceHistoryPoint } from '../../types';
import { formatCurrency } from '../../lib/utils';

const SERIES_COLORS = ['#6366F1', '#F59E0B', '#06B6D4', '#10B981', '#EC4899', '#8B5CF6'];

const SERIES_LABELS: Record<string, string> = {
  amazon: 'Amazon',
  jumia: 'Jumia',
  fnac: 'Fnac',
  cdiscount: 'Cdiscount',
};

interface PriceEvolutionChartProps {
  data: PriceHistoryPoint[];
  currency: Currency;
  sourceCurrency?: string | null;
  height?: number;
}

export function PriceEvolutionChart({
  data,
  currency,
  sourceCurrency,
  height = 290,
}: PriceEvolutionChartProps) {
  const effectiveSourceCurrency =
    sourceCurrency ?? (typeof data[0]?.currency === 'string' ? data[0].currency : undefined);

  const seriesKeys = Array.from(
    new Set(
      data.flatMap((row) =>
        Object.keys(row).filter(
          (k) => k !== 'date' && k !== 'currency' && typeof row[k] === 'number'
        )
      )
    )
  );

  if (data.length < 2 || seriesKeys.length === 0) {
    return (
      <div
        className="w-full flex flex-col items-center justify-center text-center px-4 text-xs text-[var(--text-muted)] space-y-1"
        style={{ height }}
      >
        <span className="font-medium text-[var(--text-secondary)]">
          Historique insuffisant pour calculer cette évolution.
        </span>
        <span>
          ({data.length} observation(s) enregistrée(s) — minimum 2 dates requises)
        </span>
      </div>
    );
  }

  return (
    <div className="space-y-2">
      <div className="w-full" style={{ height }}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 10, right: 16, left: 4, bottom: 4 }}>
            <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" vertical={false} />
            <XAxis
              dataKey="date"
              stroke="var(--chart-axis)"
              tick={{ fill: 'var(--chart-axis)', fontSize: 12 }}
              axisLine={false}
              tickLine={false}
            />
            <YAxis
              stroke="var(--chart-axis)"
              tick={{ fill: 'var(--chart-axis)', fontSize: 11 }}
              axisLine={false}
              tickLine={false}
              width={78}
              tickFormatter={(val: number) =>
                formatCurrency(val, currency, effectiveSourceCurrency)
              }
            />
            <Tooltip
              contentStyle={{
                backgroundColor: 'var(--chart-tooltip-bg)',
                borderColor: 'var(--border-subtle)',
                borderRadius: '0.75rem',
                fontSize: '12px',
                color: 'var(--text-primary)',
              }}
              formatter={(value) => [
                formatCurrency(Number(value ?? 0), currency, effectiveSourceCurrency),
                '',
              ]}
            />
            <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '8px' }} />
            {seriesKeys.map((key, idx) => (
              <Line
                key={key}
                type="monotone"
                dataKey={key}
                name={SERIES_LABELS[key] ?? key}
                stroke={SERIES_COLORS[idx % SERIES_COLORS.length]}
                strokeWidth={2.25}
                dot={{ r: 3.5 }}
                activeDot={{ r: 5 }}
                connectNulls
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <div className="text-[11px] font-mono text-[var(--text-muted)] flex flex-wrap justify-between gap-2">
        <span>Métrique : Prix observé ({effectiveSourceCurrency ?? 'Devise source'})</span>
        <span>
          {data.length} observation(s) · {data[0]?.date} → {data[data.length - 1]?.date}
        </span>
      </div>
    </div>
  );
}
