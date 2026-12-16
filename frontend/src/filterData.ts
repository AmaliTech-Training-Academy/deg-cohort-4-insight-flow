import type { ChartData } from './fakeData'

// Keep only the days between startDate and endDate (both included).
// Dates are written as YYYY-MM-DD, so comparing them as text works.
export function filterByDateRange(
  data: ChartData,
  startDate: string,
  endDate: string,
): ChartData {
  const labels: string[] = []
  const values: number[] = []

  for (let i = 0; i < data.labels.length; i++) {
    const date = data.labels[i]
    if (date >= startDate && date <= endDate) {
      labels.push(date)
      values.push(data.values[i])
    }
  }

  return { labels, values }
}

// Keep only the chosen region, or everything when region is "All".
export function filterByRegion(data: ChartData, region: string): ChartData {
  if (region === 'All') {
    return data
  }

  const labels: string[] = []
  const values: number[] = []

  for (let i = 0; i < data.labels.length; i++) {
    if (data.labels[i] === region) {
      labels.push(data.labels[i])
      values.push(data.values[i])
    }
  }

  return { labels, values }
}
