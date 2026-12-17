// The sentences at the top of the Overview page and above each chart.
// They are worked out from the data, so they stay true when the filters change.

import type { ChartData, GroupedChartData, Summary } from './fakeData'
import { formatDay, money } from './format'

// Rounds to one decimal place, so 0.04 counts as "no change" rather than "up 0.0".
function oneDecimal(value: number): number {
  return Math.round(value * 10) / 10
}

// "Up 0.3 on the previous 30 days", for the customer rating figure.
export function ratingChangeText(change: number): string {
  const rounded = oneDecimal(change)
  if (rounded > 0) {
    return 'Up ' + rounded.toFixed(1) + ' on the previous 30 days'
  }
  if (rounded < 0) {
    return 'Down ' + Math.abs(rounded).toFixed(1) + ' on the previous 30 days'
  }
  return 'Same as the previous 30 days'
}

// "Revenue reached $125,400 from 534 sales. Customers rate us 4.2 out of 5, up 0.3 on the previous 30 days."
export function summarySentence(summary: Summary): string {
  const sales =
    'Revenue reached ' +
    money(summary.total_revenue) +
    ' from ' +
    summary.total_sales.toLocaleString('en-US') +
    ' sales.'

  const rating = ' Customers rate us ' + summary.avg_satisfaction.toFixed(1) + ' out of 5'

  // No trend known (the real data has none yet): stop after the rating.
  if (summary.satisfaction_change === null) {
    return sales + rating + '.'
  }

  const change = oneDecimal(summary.satisfaction_change)
  let trend = ', the same as the previous 30 days.'
  if (change > 0) {
    trend = ', up ' + change.toFixed(1) + ' on the previous 30 days.'
  } else if (change < 0) {
    trend = ', down ' + Math.abs(change).toFixed(1) + ' on the previous 30 days.'
  }

  return sales + rating + trend
}

// 7-day average for each of the chosen days: that day plus the 6 days before it.
// It is worked out from all the data we have (allDays), not only the chosen days,
// so even a 7-day range gets a full average line.
// The first 6 days of data have no full week behind them, so they get null (no point drawn).
export function sevenDayAverage(allDays: ChartData, chosenDays: string[]): (number | null)[] {
  const result: (number | null)[] = []
  for (const day of chosenDays) {
    const i = allDays.labels.indexOf(day)
    if (i < 6) {
      result.push(null)
      continue
    }
    let total = 0
    for (let j = i - 6; j <= i; j++) {
      total += allDays.values[j]
    }
    result.push(total / 7)
  }
  return result
}

// "Daily revenue is up 31% since 16 Sep"
// Compares the first and last points of the 7-day average (or of the raw days when the
// range is too short for an average), so one unusual day doesn't swing the headline.
export function dailyRevenueHeadline(data: ChartData, average: (number | null)[]): string {
  if (data.values.length === 0) {
    return 'No sales on these dates'
  }
  if (data.values.length === 1) {
    return 'Revenue on ' + formatDay(data.labels[0])
  }

  const smoothed = average.filter((value): value is number => value !== null)
  const points = smoothed.length >= 2 ? smoothed : data.values
  const first = points[0]
  const last = points[points.length - 1]
  const percent = Math.round(((last - first) / first) * 100)
  const since = ' since ' + formatDay(data.labels[0])

  if (percent > 0) {
    return 'Daily revenue is up ' + percent + '%' + since
  }
  if (percent < 0) {
    return 'Daily revenue is down ' + Math.abs(percent) + '%' + since
  }
  return 'Daily revenue is flat' + since
}

// 0.335 -> "a third", 0.26 -> "a quarter", 0.41 -> "41%"
function shareInWords(share: number): string {
  if (Math.abs(share - 1 / 2) <= 0.02) {
    return 'half'
  }
  if (Math.abs(share - 1 / 3) <= 0.02) {
    return 'a third'
  }
  if (Math.abs(share - 1 / 4) <= 0.02) {
    return 'a quarter'
  }
  return Math.round(share * 100) + '%'
}

// "Laptop sales bring in a third of revenue"
export function topProductHeadline(data: ChartData, totalRevenue: number): string {
  if (data.values.length === 0 || totalRevenue <= 0) {
    return 'Top products by revenue'
  }
  const top = data.values.indexOf(Math.max(...data.values))
  const share = data.values[top] / totalRevenue
  return data.labels[top] + ' sales bring in ' + shareInWords(share) + ' of revenue'
}

// Title and a short note for the region chart, e.g.
// "Ghana leads Rwanda every month, but the gap is closing" /
// "Rwanda was 18% behind in Sep 2026 and 11% behind in Dec 2026."
// Only the first two regions are compared; we have two today.
export function regionHeadline(data: GroupedChartData): { title: string; note: string } {
  const last = data.labels.length - 1

  if (data.series.length === 0 || last < 0) {
    return { title: 'Revenue by region', note: '' }
  }

  if (data.series.length === 1) {
    const only = data.series[0]
    const best = only.values.indexOf(Math.max(...only.values))
    return { title: only.name + ' revenue was highest in ' + data.labels[best], note: '' }
  }

  let leader = data.series[0]
  let other = data.series[1]
  if (other.values.every((value, i) => value > leader.values[i])) {
    leader = data.series[1]
    other = data.series[0]
  }

  const leadsEveryMonth = leader.values.every((value, i) => value > other.values[i])
  if (!leadsEveryMonth) {
    return { title: leader.name + ' and ' + other.name + ' take turns in the lead', note: '' }
  }

  // How far behind the other region is, as a share of the leader's revenue.
  const gapAt = (i: number) => (leader.values[i] - other.values[i]) / leader.values[i]
  const firstGap = gapAt(0)
  const lastGap = gapAt(last)
  const percent = (gap: number) => Math.round(gap * 100) + '%'

  if (last === 0) {
    return {
      title: leader.name + ' leads ' + other.name,
      note: other.name + ' was ' + percent(firstGap) + ' behind in ' + data.labels[0] + '.',
    }
  }

  let title = leader.name + ' leads ' + other.name + ' every month'
  if (lastGap < firstGap - 0.01) {
    title += ', but the gap is closing'
  } else if (lastGap > firstGap + 0.01) {
    title += ', and the gap is growing'
  }

  const note =
    other.name +
    ' was ' +
    percent(firstGap) +
    ' behind in ' +
    data.labels[0] +
    ' and ' +
    percent(lastGap) +
    ' behind in ' +
    data.labels[last] +
    '.'

  return { title, note }
}
