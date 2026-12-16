import type { ChartData, GroupedChartData } from './fakeData'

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

// Keep only the chosen region's series, or every series when region is "All".
export function filterByRegion(
  data: GroupedChartData,
  region: string,
): GroupedChartData {
  if (region === 'All') {
    return data
  }

  const series = []
  for (let i = 0; i < data.series.length; i++) {
    if (data.series[i].name === region) {
      series.push(data.series[i])
    }
  }

  return { labels: data.labels, series: series }
}
