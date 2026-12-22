import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { Language } from '../../types';

interface SentimentChartProps {
  counts: { positive: number; neutral: number; negative: number };
  lang: Language;
  height?: number;
}

export function SentimentChart({
  counts,
  lang,
  height = 270,
}: SentimentChartProps) {
  const data = [
    {
      name: lang === 'fr' ? 'Positifs' : 'Positive',
      count: counts.positive,
      color: '#10B981',
    },
    {
      name: lang === 'fr' ? 'Neutres' : 'Neutral',
      count: counts.neutral,
      color: '#F59E0B',
    },
    {
      name: lang === 'fr' ? 'Négatifs' : 'Negative',
      count: counts.negative,
      color: '#EF4444',
    },
  ];

  return (
    <div className="w-full" style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 10, right: 24, left: 16, bottom: 10 }}>
          <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" horizontal={false} />
          <XAxis
            type="number"
            allowDecimals={false}
            stroke="var(--chart-axis)"
            tick={{ fill: 'var(--chart-axis)', fontSize: 12 }}
            axisLine={false}
            tickLine={false}
          />
          <YAxis
            type="category"
            dataKey="name"
            width={118}
            stroke="var(--chart-axis)"
            tick={{ fill: 'var(--chart-axis)', fontSize: 12 }}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip
            contentStyle={{
              backgroundColor: 'var(--chart-tooltip-bg)',
              borderColor: 'var(--border-subtle)',
              borderRadius: '0.75rem',
              fontSize: '12px',
              color: 'var(--text-primary)',
            }}
          />
          <Legend wrapperStyle={{ fontSize: '12px' }} />
          <Bar
            dataKey="count"
            name={lang === 'fr' ? 'Nombre d’avis' : 'Review count'}
            radius={[0, 6, 6, 0]}
            barSize={26}
          >
            {data.map((entry, idx) => (
              <Cell key={idx} fill={entry.color} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
