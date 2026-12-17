import { useState } from 'react'
import Filters from '../components/Filters'
import MetricCard from '../components/MetricCard'
import LineChart from '../components/LineChart'
import BarChart from '../components/BarChart'
import GroupedBarChart from '../components/GroupedBarChart'
import {
  fakeSummary,
  fakeDailyRevenue,
  fakeTopProducts,
  fakeMonthlyRevenueByRegion,
  FIRST_DAY,
  LAST_DAY,
} from '../fakeData'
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

function OverviewPage() {
  const summary = fakeSummary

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

  // Recalculated every time a filter changes.
  const dailyRevenue = filterByDateRange(fakeDailyRevenue, startDate, endDate)
  const revenueByRegion = filterByRegion(fakeMonthlyRevenueByRegion, region)

  // Blue note when the rating went up, orange when it went down.
  let ratingTrend: 'up' | 'down' | undefined
  if (summary.satisfaction_change > 0) {
    ratingTrend = 'up'
  } else if (summary.satisfaction_change < 0) {
    ratingTrend = 'down'
  }

  return (
    <div className="page page-overview">
      <div className="container">
        <h1 className="visually-hidden">Overview</h1>

        <Filters
          startDate={startDate}
          endDate={endDate}
          region={region}
          firstDay={FIRST_DAY}
          lastDay={LAST_DAY}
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
            note={ratingChangeText(summary.satisfaction_change)}
            trend={ratingTrend}
          />
          <MetricCard
            title="Stock turnover"
            value={summary.inventory_turnover.toFixed(1) + ' times'}
            note="Stock sold through in the period"
          />
        </div>

        <LineChart data={dailyRevenue} allDays={fakeDailyRevenue} />

        <div className="chart-pair">
          <BarChart data={fakeTopProducts} totalRevenue={summary.total_revenue} />
          <GroupedBarChart data={revenueByRegion} />
        </div>

        <p className="footnote">Sample data until the reports endpoint is ready.</p>
      </div>
    </div>
  )
}

export default OverviewPage
