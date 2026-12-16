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
  labels: ['Dec 8', 'Dec 9', 'Dec 10', 'Dec 11', 'Dec 12', 'Dec 13', 'Dec 14'],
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
