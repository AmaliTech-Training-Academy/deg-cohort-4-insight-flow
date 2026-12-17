import { useEffect, useState } from 'react'
import Filters from '../components/Filters'
import LineChart from '../components/LineChart'
import BarChart from '../components/BarChart'
import GroupedBarChart from '../components/GroupedBarChart'
import ReportSection from '../components/ReportSection'
import RatingScale from '../components/RatingScale'
import { PrintIcon } from '../components/Icons'
import { FIRST_DAY, LAST_DAY } from '../fakeData'
import { SessionExpiredError } from '../api'
import { loadOverviewData, SAMPLE_DATA } from '../overviewData'
import type { OverviewData } from '../overviewData'
import { filterByDateRange, filterByRegion } from '../filterData'
import { recall, remember } from '../remember'
import { formatRange } from '../format'
import { SALES_FILTERS_KEY } from './SalesTracePage'
import {
  dailyRevenueHeadline,
  regionHeadline,
  sevenDayAverage,
  summarySentence,
  topProductHeadline,
} from '../insights'
import { customerFacts, productFacts, ratingHeadline, regionFacts, revenueFacts } from '../reportFacts'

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
  // Opens the Sales behind the figures page (US-14).
  onOpenSales: () => void
}

function OverviewPage({ onSessionExpired, onOpenSales }: OverviewPageProps) {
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
        // Make the date filter fit the real days (they differ from the sample's).
        const first = real.dailyRevenue.labels[0]
        const last = real.dailyRevenue.labels[real.dailyRevenue.labels.length - 1]
        const fittedStart = startDate === FIRST_DAY || startDate < first || startDate > last ? first : startDate
        const fittedEnd = endDate === LAST_DAY || endDate < first || endDate > last ? last : endDate
        if (fittedStart !== startDate || fittedEnd !== endDate) {
          // These figures are for the wrong dates: don't show them. Changing the
          // dates loads the page again, and that answer is the one shown.
          setStartDate(fittedStart)
          setEndDate(fittedEnd)
          return
        }
        setData(real)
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

  // The 7-day average for the chosen days, used for the revenue title and facts.
  const average = sevenDayAverage(data.dailyRevenue, dailyRevenue.labels)

  // The rating before, if the backend tells us how much it changed.
  const previousRating =
    summary.satisfaction_change === null ? null : summary.avg_satisfaction - summary.satisfaction_change

  // "Sales report, 16 Sep to 14 Dec 2026" or "Sales report for Ghana, ..."
  const reportTitle =
    'Sales report' + (region === 'All' ? '' : ' for ' + region) + ', ' + formatRange(startDate, endDate)

  // Leave the filters for the sales page, then open it. JSON.stringify turns them into
  // text, because sessionStorage only keeps text. "All" means no country at all.
  function openSales() {
    const filters = {
      startDate: startDate,
      endDate: endDate,
      country: region === 'All' ? undefined : region,
    }
    remember(SALES_FILTERS_KEY, JSON.stringify(filters))
    onOpenSales()
  }

  return (
    <div className="page page-overview">
      <div className="container">
        <Filters
          startDate={startDate}
          endDate={endDate}
          region={region}
          firstDay={firstDay}
          lastDay={lastDay}
          onStartDateChange={changeStartDate}
          onEndDateChange={changeEndDate}
          onRegionChange={changeRegion}
        >
          {/* The browser's print window can also save the page as a PDF. */}
          <button type="button" className="btn pill-secondary print-button" onClick={() => window.print()}>
            <PrintIcon />
            Print or save as PDF
          </button>
        </Filters>

        <h1 className="report-title">{reportTitle}</h1>
        <p className="report-lede">{summarySentence(summary)}</p>
        {/* Only for real data: the list of sales would not match the sample figures. */}
        {!data.isSample && (
          <button type="button" className="text-link trace-link" onClick={openSales}>
            See the sales behind this →
          </button>
        )}

        {/* One section per topic: the finding and its numbers on the left, the chart on the right. */}
        <div className="report">
          <ReportSection
            title={dailyRevenueHeadline(dailyRevenue, average)}
            facts={revenueFacts(summary, dailyRevenue, average)}
          >
            <LineChart data={dailyRevenue} allDays={data.dailyRevenue} withTitle={false} />
          </ReportSection>

          <ReportSection
            title={topProductHeadline(data.topProducts, summary.total_revenue)}
            facts={productFacts(data.topProducts, summary.total_revenue)}
          >
            <BarChart data={data.topProducts} totalRevenue={summary.total_revenue} withTitle={false} />
          </ReportSection>

          <ReportSection title={regionHeadline(revenueByRegion).title} facts={regionFacts(revenueByRegion)}>
            <GroupedBarChart data={revenueByRegion} withTitle={false} />
          </ReportSection>

          <ReportSection title={ratingHeadline(summary)} facts={customerFacts(summary)}>
            {summary.avg_satisfaction > 0 && (
              <RatingScale rating={summary.avg_satisfaction} previous={previousRating} />
            )}
            <p className="chart-note">
              Average rating from customer survey answers, out of 5.
              {/* Feedback has no region, so the rating always covers every region. */}
              {region !== 'All' && ' Feedback has no region, so this covers all regions.'}
            </p>
          </ReportSection>
        </div>

        {data.isSample && (
          <p className="footnote">Sample data: the real figures could not be loaded yet.</p>
        )}
      </div>
    </div>
  )
}

export default OverviewPage
