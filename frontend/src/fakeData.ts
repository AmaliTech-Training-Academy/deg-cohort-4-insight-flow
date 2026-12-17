// Pretend data until the backend endpoint GET /api/reports/summary exists.
// The shape matches the API we proposed, so swapping to real data is easy.

export type Summary = {
  total_revenue: number
  total_sales: number
  avg_order_value: number
  avg_satisfaction: number
  satisfaction_change: number | null // compared with the previous 30 days (US-10); null = not known
  inventory_turnover: number | null // how many times stock was sold through; null = no stock data
}

export const fakeSummary: Summary = {
  total_revenue: 125400,
  total_sales: 534,
  avg_order_value: 234.83,
  avg_satisfaction: 4.2,
  satisfaction_change: 0.3,
  inventory_turnover: 5.2,
}

// Data for one chart: names along the bottom (labels) and one number per name (values).
export type ChartData = {
  labels: string[]
  values: number[]
}

// 90 days of revenue, from 2026-09-16 to 2026-12-14 (US-08).
// Built with a loop and a fixed pattern (no random numbers), so the chart looks the same every time.
function makeDailyRevenue(): ChartData {
  const labels: string[] = []
  const values: number[] = []
  const firstDay = new Date(Date.UTC(2026, 8, 16)) // months count from 0, so 8 = September

  for (let i = 0; i < 90; i++) {
    const day = new Date(firstDay)
    day.setUTCDate(firstDay.getUTCDate() + i)
    labels.push(day.toISOString().slice(0, 10)) // "YYYY-MM-DD"

    // Slow growth over time, plus a weekly up-and-down pattern.
    values.push(14000 + i * 60 + (i % 7) * 700)
  }

  return { labels, values }
}

export const fakeDailyRevenue: ChartData = makeDailyRevenue()

// The first and last day of the sample data, used as the default date filter.
export const FIRST_DAY = fakeDailyRevenue.labels[0]
export const LAST_DAY = fakeDailyRevenue.labels[fakeDailyRevenue.labels.length - 1]

export const fakeTopProducts: ChartData = {
  labels: ['Laptop', 'Phone', 'Headphones', 'Monitor', 'Keyboard'],
  values: [42000, 31500, 18700, 15200, 9800],
}

// Data for a grouped chart: several named series that share the same labels.
export type GroupedChartData = {
  labels: string[]
  series: { name: string; values: number[] }[]
}

// Monthly revenue for each region, side by side (US-11).
export const fakeMonthlyRevenueByRegion: GroupedChartData = {
  labels: ['Sep 2026', 'Oct 2026', 'Nov 2026', 'Dec 2026'],
  series: [
    { name: 'Ghana', values: [148000, 312000, 335000, 171000] },
    { name: 'Rwanda', values: [121000, 268000, 301000, 152000] },
  ],
}
