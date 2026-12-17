// Everything the Overview page shows, loaded from the backend's /api/metrics endpoints
// and turned into the same shapes the charts already use for the sample data.

import { getMetric } from './api'
import type { MetricResult } from './api'
import {
  fakeSummary,
  fakeDailyRevenue,
  fakeTopProducts,
  fakeMonthlyRevenueByRegion,
} from './fakeData'
import type { ChartData, GroupedChartData, Summary } from './fakeData'

export type OverviewData = {
  summary: Summary
  dailyRevenue: ChartData
  topProducts: ChartData
  revenueByRegion: GroupedChartData
  isSample: boolean // true when these are the made-up numbers
}

// The made-up numbers, used when the real ones can't be loaded.
export const SAMPLE_DATA: OverviewData = {
  summary: fakeSummary,
  dailyRevenue: fakeDailyRevenue,
  topProducts: fakeTopProducts,
  revenueByRegion: fakeMonthlyRevenueByRegion,
  isSample: true,
}

// Charts need numbers: a missing value (null) counts as 0.
function numbers(values: (number | null)[]): number[] {
  const result: number[] = []
  for (const value of values) {
    result.push(value === null ? 0 : value)
  }
  return result
}

// A number from a summary, or null if it is missing.
function numberOrNull(summary: MetricResult['summary'], key: string): number | null {
  if (summary === null || typeof summary[key] !== 'number') {
    return null
  }
  return summary[key] as number
}

// "2026-09" -> "Sep 2026"
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
function monthLabel(yearMonth: string): string {
  const [year, month] = yearMonth.split('-')
  return MONTHS[Number(month) - 1] + ' ' + year
}

// The backend gives one series per city ("Ghana-Accra", "Ghana-Kumasi", ...).
// The chart compares countries, so add the cities of each country together.
function revenueByCountry(regions: MetricResult): GroupedChartData {
  if (regions.monthly === null) {
    return { labels: [], series: [] }
  }
  const months = regions.monthly.labels
  const ghana = new Array(months.length).fill(0)
  const rwanda = new Array(months.length).fill(0)

  for (const city of regions.monthly.series) {
    const values = numbers(city.values)
    for (let i = 0; i < months.length; i++) {
      if (city.name.startsWith('Ghana')) {
        ghana[i] += values[i]
      } else if (city.name.startsWith('Rwanda')) {
        rwanda[i] += values[i]
      }
    }
  }

  return {
    labels: months.map(monthLabel),
    series: [
      { name: 'Ghana', values: ghana },
      { name: 'Rwanda', values: rwanda },
    ],
  }
}

// Loads all the figures at once. Returns null when the warehouse has no sales yet.
// Throws if the backend can't be reached or answers with an error.
export async function loadOverviewData(): Promise<OverviewData | null> {
  // Ask for all five metrics at the same time instead of one after the other.
  const [daily, top, satisfaction, inventory, regions] = await Promise.all([
    getMetric('daily-revenue'),
    getMetric('top-products'),
    getMetric('satisfaction'),
    getMetric('inventory-turnover'),
    getMetric('regional-comparison'),
  ])

  if (daily.labels.length === 0) {
    return null
  }

  // Sales and average order come from the regions table: one row per city.
  let orders = 0
  for (const row of regions.rows) {
    if (typeof row.orders === 'number') {
      orders += row.orders
    }
  }
  const totalRevenue = numberOrNull(daily.summary, 'total_revenue') || 0

  const summary: Summary = {
    total_revenue: totalRevenue,
    total_sales: orders,
    avg_order_value: orders > 0 ? totalRevenue / orders : 0,
    avg_satisfaction: numberOrNull(satisfaction.summary, 'average_rating') || 0,
    satisfaction_change: null, // the backend has no trend yet
    inventory_turnover: numberOrNull(inventory.summary, 'overall_turnover'),
  }

  return {
    summary: summary,
    dailyRevenue: { labels: daily.labels, values: numbers(daily.values) },
    topProducts: { labels: top.labels, values: numbers(top.values) },
    revenueByRegion: revenueByCountry(regions),
    isSample: false,
  }
}
