// The short facts listed next to each chart in the report layout of the Overview,
// e.g. "Best day: 8 Dec, $23,180". All worked out from the figures already loaded.

import type { ChartData, GroupedChartData, Summary } from './fakeData'
import { formatDay, money, moneyShort } from './format'

export type Fact = {
  label: string
  value: string
}

// Revenue section: total, latest 7-day average, best day.
export function revenueFacts(summary: Summary, days: ChartData, average: (number | null)[]): Fact[] {
  const facts: Fact[] = [{ label: 'Total revenue', value: money(summary.total_revenue) }]

  // The last day that has an average.
  const averages = average.filter((value): value is number => value !== null)
  if (averages.length > 0) {
    facts.push({ label: '7-day average now', value: money(averages[averages.length - 1]) + ' a day' })
  }

  if (days.values.length > 0) {
    const best = days.values.indexOf(Math.max(...days.values))
    facts.push({ label: 'Best day', value: formatDay(days.labels[best]) + ', ' + money(days.values[best]) })
  }
  return facts
}

// Products section: the best seller, the top products together, and their share of revenue.
export function productFacts(products: ChartData, totalRevenue: number): Fact[] {
  if (products.values.length === 0) {
    return []
  }
  const best = products.values.indexOf(Math.max(...products.values))
  const together = products.values.reduce((sum, value) => sum + value, 0)
  const count = products.values.length

  const facts: Fact[] = [
    { label: products.labels[best] + ' sales', value: money(products.values[best]) },
    { label: 'Top ' + count + ' products', value: money(together) },
  ]
  if (totalRevenue > 0) {
    facts.push({
      label: 'Top ' + count + ', share of revenue',
      value: Math.round((together / totalRevenue) * 100) + '%',
    })
  }
  return facts
}

// Regions section: each country's total for the months shown, and how far the
// smaller one is behind in the first and last month.
export function regionFacts(data: GroupedChartData): Fact[] {
  const months = data.labels
  if (months.length === 0 || data.series.length === 0) {
    return []
  }
  // Month labels look like "Sep 2026". Write the year once when both ends share it.
  const first = months[0]
  const lastMonth = months[months.length - 1]
  const shortName = (month: string) => month.split(' ')[0]
  let period = first
  if (months.length > 1) {
    period = first.endsWith(lastMonth.slice(-4)) ? shortName(first) + ' to ' + lastMonth : first + ' to ' + lastMonth
  }

  const totals = data.series.map((series) => ({
    name: series.name,
    values: series.values,
    total: series.values.reduce((sum, value) => sum + value, 0),
  }))
  const facts: Fact[] = totals.map((series) => ({
    label: series.name + ', ' + period,
    value: moneyShort(series.total),
  }))

  // One country: add its best month instead of a gap.
  if (totals.length === 1) {
    const only = totals[0]
    const best = only.values.indexOf(Math.max(...only.values))
    facts.push({ label: 'Best month', value: months[best] })
    return facts
  }

  // Two countries: the gap, only when the leader really leads in both months we compare.
  const [leader, other] = totals[0].total >= totals[1].total ? [totals[0], totals[1]] : [totals[1], totals[0]]
  const last = months.length - 1
  const gapAt = (i: number) =>
    leader.values[i] > 0 && leader.values[i] >= other.values[i]
      ? Math.round(((leader.values[i] - other.values[i]) / leader.values[i]) * 100)
      : null
  const firstGap = gapAt(0)
  const lastGap = gapAt(last)
  if (firstGap !== null && lastGap !== null && last > 0) {
    // e.g. "Gap, Sep then Dec: 18% then 11%" (how far the smaller country is behind).
    facts.push({
      label: 'Gap, ' + shortName(first) + ' then ' + shortName(lastMonth),
      value: firstGap + '% then ' + lastGap + '%',
    })
  }
  return facts
}

// Customers section: the other headline numbers.
export function customerFacts(summary: Summary): Fact[] {
  return [
    { label: 'Sales', value: summary.total_sales.toLocaleString('en-US') },
    { label: 'Average order', value: money(summary.avg_order_value, 2) },
    {
      label: 'Stock turnover',
      value: summary.inventory_turnover === null ? 'No data yet' : summary.inventory_turnover.toFixed(1) + ' times',
    },
  ]
}

// "Customers rate us 4.2 out of 5, up 0.3"
export function ratingHeadline(summary: Summary): string {
  if (summary.avg_satisfaction <= 0) {
    return 'No customer ratings for these dates yet'
  }
  const text = 'Customers rate us ' + summary.avg_satisfaction.toFixed(1) + ' out of 5'
  if (summary.satisfaction_change === null) {
    return text
  }
  const change = Math.round(summary.satisfaction_change * 10) / 10
  if (change > 0) {
    return text + ', up ' + change.toFixed(1)
  }
  if (change < 0) {
    return text + ', down ' + Math.abs(change).toFixed(1)
  }
  return text + ', the same as before'
}
