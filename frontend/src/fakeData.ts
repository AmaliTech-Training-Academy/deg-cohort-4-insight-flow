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
