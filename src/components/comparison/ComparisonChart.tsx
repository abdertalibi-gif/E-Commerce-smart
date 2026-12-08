import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { Currency, PriceComparisonEntry } from '../../types';
import { formatCurrency } from '../../lib/utils';

interface ComparisonChartProps {
  entry: PriceComparisonEntry;
  currency: Currency;
}

export function ComparisonChart({ entry, currency }: ComparisonChartProps) {
  const data = entry.offers.map((offer) => ({
    platform: offer.platform,
    seller: offer.seller,
    price: offer.price,
    isCheapest: offer.platform === entry.cheapestPlatform,
  }));

  return (
    <div className="w-full h-60">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 12, right: 20, left: 4, bottom: 4 }}>
          <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" vertical={false} />
          <XAxis
            dataKey="platform"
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
            tickFormatter={(val: number) => formatCurrency(val, currency, entry.currency)}
          />
          <Tooltip
            contentStyle={{
              backgroundColor: 'var(--chart-tooltip-bg)',
              borderColor: 'var(--border-subtle)',
              borderRadius: '0.75rem',
              fontSize: '12px',
              color: 'var(--text-primary)',
            }}
            formatter={(val) => [formatCurrency(Number(val ?? 0), currency, entry.currency), 'Prix']}
          />
          <Bar dataKey="price" radius={[6, 6, 0, 0]} barSize={44}>
            {data.map((d, idx) => (
              <Cell key={idx} fill={d.isCheapest ? '#10B981' : '#6366F1'} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
