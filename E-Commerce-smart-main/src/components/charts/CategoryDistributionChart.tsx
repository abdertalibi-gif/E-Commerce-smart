import { Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts';
import type { Product } from '../../types';

const CATEGORY_COLORS = ['#6366F1', '#06B6D4', '#10B981', '#F59E0B', '#8B5CF6', '#EC4899'];

interface CategoryDistributionChartProps {
  products: Product[];
  height?: number;
}

export function CategoryDistributionChart({
  products,
  height = 270,
}: CategoryDistributionChartProps) {
  const counts = products.reduce<Record<string, number>>((acc, prod) => {
    acc[prod.category] = (acc[prod.category] ?? 0) + 1;
    return acc;
  }, {});

  const data = Object.entries(counts)
    .map(([name, value]) => ({ name, value }))
    .sort((a, b) => b.value - a.value);

  if (data.length === 0) {
    return (
      <div
        className="w-full flex items-center justify-center text-center px-4 text-xs text-[var(--text-muted)]"
        style={{ height }}
      >
        Aucune catégorie vérifiée disponible pour le moment.
      </div>
    );
  }

  const total = data.reduce((sum, d) => sum + d.value, 0);

  return (
    <div className="w-full" style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        <PieChart>
          <Pie
            data={data}
            dataKey="value"
            nameKey="name"
            cx="50%"
            cy="46%"
            innerRadius={56}
            outerRadius={86}
            paddingAngle={3}
          >
            {data.map((_, idx) => (
              <Cell key={idx} fill={CATEGORY_COLORS[idx % CATEGORY_COLORS.length]} />
            ))}
          </Pie>
          <Tooltip
            contentStyle={{
              backgroundColor: 'var(--chart-tooltip-bg)',
              borderColor: 'var(--border-subtle)',
              borderRadius: '0.75rem',
              fontSize: '12px',
              color: 'var(--text-primary)',
            }}
            formatter={(value) => {
              const n = Number(value ?? 0);
              const pct = total > 0 ? ((n / total) * 100).toFixed(1) : '0.0';
              return [`${n} produit(s) (${pct}%)`, ''];
            }}
          />
          <Legend wrapperStyle={{ fontSize: '12px' }} />
        </PieChart>
      </ResponsiveContainer>
    </div>
  );
}
