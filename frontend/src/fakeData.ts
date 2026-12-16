// Pretend data until the backend endpoint GET /api/reports/summary exists.
// The shape matches the API we proposed, so swapping to real data is easy.

export type Summary = {
  total_revenue: number
  total_sales: number
  avg_order_value: number
  avg_satisfaction: number
}

export const fakeSummary: Summary = {
  total_revenue: 125400,
  total_sales: 534,
  avg_order_value: 234.83,
  avg_satisfaction: 4.2,
}

// Data for one chart: names along the bottom (labels) and one number per name (values).
export type ChartData = {
  labels: string[]
  values: number[]
}

export const fakeDailyRevenue: ChartData = {
  labels: [
    '2026-12-08',
    '2026-12-09',
    '2026-12-10',
    '2026-12-11',
    '2026-12-12',
    '2026-12-13',
    '2026-12-14',
  ],
  values: [15200, 17800, 16100, 19400, 21000, 18300, 17600],
}

export const fakeTopProducts: ChartData = {
  labels: ['Laptop', 'Phone', 'Headphones', 'Monitor', 'Keyboard'],
  values: [42000, 31500, 18700, 15200, 9800],
}

export const fakeRevenueByRegion: ChartData = {
  labels: ['North', 'South', 'East', 'West'],
  values: [38200, 29500, 33100, 24600],
}
