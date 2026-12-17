import { useEffect, useState } from 'react'
import Filters from '../components/Filters'
import MetricCard from '../components/MetricCard'
import LineChart from '../components/LineChart'
import BarChart from '../components/BarChart'
import GroupedBarChart from '../components/GroupedBarChart'
import { FIRST_DAY, LAST_DAY } from '../fakeData'
import { SessionExpiredError } from '../api'
import { loadOverviewData, SAMPLE_DATA } from '../overviewData'
import type { OverviewData } from '../overviewData'
import { filterByDateRange, filterByRegion } from '../filterData'
import { recall, remember } from '../remember'
import { money } from '../format'
import { ratingChangeText, summarySentence } from '../insights'

// A saved date, used only if it is inside the data we have (YYYY-MM-DD text
// compares in date order). Otherwise the default.
function savedDate(key: string, fallback: string): string {
  const saved = recall(key, fallback)
  if (saved < FIRST_DAY || saved > LAST_DAY) {
    return fallback
  }
  return saved
}

// The saved region, used only if it is one of the tabs. Otherwise "All".
function savedRegion(): string {
  const saved = recall('overview_region', 'All')
  if (saved === 'Ghana' || saved === 'Rwanda') {
    return saved
  }
  return 'All'
}

type OverviewPageProps = {
  onSessionExpired: () => void
}

function OverviewPage({ onSessionExpired }: OverviewPageProps) {
  // The figures on the page. null while they are loading.
  const [data, setData] = useState<OverviewData | null>(null)

  // The filter values the user has picked. Each one starts from what was
  // picked before the last refresh, or from the default.
  const [startDate, setStartDate] = useState(savedDate('overview_start', FIRST_DAY))
  const [endDate, setEndDate] = useState(savedDate('overview_end', LAST_DAY))
  const [region, setRegion] = useState(savedRegion())

  // Each change is shown and also saved for the next refresh.
  function changeStartDate(value: string) {
    setStartDate(value)
    remember('overview_start', value)
  }

  function changeEndDate(value: string) {
    setEndDate(value)
    remember('overview_end', value)
  }

  function changeRegion(value: string) {
    setRegion(value)
    remember('overview_region', value)
  }

  // Load the real figures when the page opens, and again whenever a filter changes.
  useEffect(() => {
    // If the filters change again before this answer arrives, this answer is out of date:
    // the cleanup below sets ignore, so an older answer never replaces a newer one.
    let ignore = false

    loadOverviewData({ startDate: startDate, endDate: endDate, region: region })
      .then((real) => {
        if (ignore) {
          return
        }
        if (real === null) {
          // The warehouse has no sales yet: show the sample instead of an empty page.
          setData(SAMPLE_DATA)
          return
        }
        setData(real)
        // Make the date filter fit the real days (they differ from the sample's).
        const first = real.dailyRevenue.labels[0]
        const last = real.dailyRevenue.labels[real.dailyRevenue.labels.length - 1]
        setStartDate((current) => (current === FIRST_DAY || current < first || current > last ? first : current))
        setEndDate((current) => (current === LAST_DAY || current < first || current > last ? last : current))
      })
      .catch((err) => {
        if (ignore) {
          return
        }
        if (err instanceof SessionExpiredError) {
          onSessionExpired()
          return
        }
        // Backend down or metrics not ready: show the sample so the page still works,
        // unless real figures are already on screen (then keep showing those).
        setData((current) => (current === null ? SAMPLE_DATA : current))
      })

    return () => {
      ignore = true
    }
  }, [startDate, endDate, region, onSessionExpired])

  if (data === null) {
    return (
      <div className="page page-overview">
        <div className="container">
          <p className="notice">Loading the figures…</p>
        </div>
      </div>
    )
  }

  const summary = data.summary
  const firstDay = data.dailyRevenue.labels[0]
  const lastDay = data.dailyRevenue.labels[data.dailyRevenue.labels.length - 1]

  // Recalculated every time a filter changes.
  const dailyRevenue = filterByDateRange(data.dailyRevenue, startDate, endDate)
  const revenueByRegion = filterByRegion(data.revenueByRegion, region)

  // Blue note when the rating went up, orange when it went down.
  let ratingTrend: 'up' | 'down' | undefined
  if (summary.satisfaction_change !== null && summary.satisfaction_change > 0) {
    ratingTrend = 'up'
  } else if (summary.satisfaction_change !== null && summary.satisfaction_change < 0) {
    ratingTrend = 'down'
  }

  // Feedback has no region, so the rating always covers every region.
  let ratingNote: string | undefined
  if (summary.satisfaction_change !== null) {
    ratingNote = ratingChangeText(summary.satisfaction_change)
  } else if (region !== 'All') {
    ratingNote = 'All regions: feedback has no region'
  }

  return (
    <div className="page page-overview">
      <div className="container">
        <h1 className="visually-hidden">Overview</h1>

        <Filters
          startDate={startDate}
          endDate={endDate}
          region={region}
          firstDay={firstDay}
          lastDay={lastDay}
          onStartDateChange={changeStartDate}
          onEndDateChange={changeEndDate}
          onRegionChange={changeRegion}
        />

        {/* The headline numbers, said as a sentence first. */}
        <p className="summary">{summarySentence(summary)}</p>

        <div className="figures">
          <MetricCard title="Total revenue" value={money(summary.total_revenue)} />
          <MetricCard title="Sales" value={summary.total_sales.toLocaleString('en-US')} />
          <MetricCard title="Average order" value={money(summary.avg_order_value, 2)} />
          <MetricCard
            title="Customer rating"
            value={summary.avg_satisfaction.toFixed(1)}
            unit="/ 5"
            note={ratingNote}
            trend={ratingTrend}
          />
          <MetricCard
            title="Stock turnover"
            value={summary.inventory_turnover === null ? 'No data yet' : summary.inventory_turnover.toFixed(1) + ' times'}
            note="Stock sold through in the period"
          />
        </div>

        <LineChart data={dailyRevenue} allDays={data.dailyRevenue} />

        <div className="chart-pair">
          <BarChart data={data.topProducts} totalRevenue={summary.total_revenue} />
          <GroupedBarChart data={revenueByRegion} />
        </div>

        {data.isSample && (
          <p className="footnote">Sample data: the real figures could not be loaded yet.</p>
        )}
      </div>
    </div>
  )
}

export default OverviewPage
