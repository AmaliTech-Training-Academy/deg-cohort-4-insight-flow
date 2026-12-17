import { useEffect, useState } from 'react'
import { getSalesTrace, SessionExpiredError } from '../api'
import type { MetricFilters, SalesTracePage as TracePage, TracedSale } from '../api'
import { formatDayTime, formatDayWithYear, formatRange, money } from '../format'
import { recall } from '../remember'

// Where the Overview leaves its filters before opening this page (as JSON text).
export const SALES_FILTERS_KEY = 'sales_filters'

// How many sales to show on one page of the table.
const PAGE_SIZE = 25

// The filters saved by the Overview, or none (= every sale) if there are none.
function savedFilters(): MetricFilters {
  const saved = recall(SALES_FILTERS_KEY, '')
  if (saved === '') {
    return {}
  }
  try {
    return JSON.parse(saved)
  } catch {
    // A broken note: ignore it.
    return {}
  }
}

// "1 Nov to 30 Nov 2026 · Rwanda", or "All dates · All regions".
function filtersText(filters: MetricFilters): string {
  let dates = 'All dates'
  if (filters.startDate && filters.endDate) {
    dates = formatRange(filters.startDate, filters.endDate)
  }
  return dates + ' · ' + (filters.country ? filters.country : 'All regions')
}

// Where a sale came from, in plain words: the uploaded file, or the orders feed.
function sourceText(sale: TracedSale): string {
  if (sale.source === 'orders_api') {
    return 'Online orders feed'
  }
  if (sale.files.length > 0) {
    return sale.files.join(', ')
  }
  return 'POS upload'
}

type SalesTracePageProps = {
  onSessionExpired: () => void
  // Goes back to the Overview (its own filters are remembered, so nothing is lost).
  onBack: () => void
}

// US-14: every sale counted in the Overview revenue, with where it came from.
function SalesTracePage({ onSessionExpired, onBack }: SalesTracePageProps) {
  // Read once when the page opens.
  const [filters] = useState<MetricFilters>(savedFilters())
  const [page, setPage] = useState(0) // 0 = first page
  const [data, setData] = useState<TracePage | null>(null)
  const [error, setError] = useState('')

  // Load one page of sales when the page opens and when the page number changes.
  useEffect(() => {
    let ignore = false
    getSalesTrace(filters, PAGE_SIZE, page * PAGE_SIZE)
      .then((answer) => {
        if (!ignore) {
          setData(answer)
        }
      })
      .catch((err) => {
        if (ignore) {
          return
        }
        if (err instanceof SessionExpiredError) {
          onSessionExpired()
        } else {
          setError(err instanceof Error ? err.message : 'Could not load the sales.')
        }
      })
    return () => {
      ignore = true
    }
  }, [filters, page, onSessionExpired])

  // Page count from the total, e.g. 87 sales / 25 = 4 pages.
  const pageCount = data === null ? 0 : Math.ceil(data.total_rows / PAGE_SIZE)

  return (
    <div className="page">
      <div className="container page-hero">
        <button type="button" className="text-link back-link" onClick={onBack}>
          ← Back to the Overview
        </button>
        <h1 className="page-title">Sales behind the figures</h1>
        <p className="page-intro">{filtersText(filters)}</p>
      </div>

      <div className="container page-sales">
        {error && <p className="error-text">{error}</p>}
        {!error && data === null && <p className="notice">Loading the sales…</p>}

        {/* No sales for these filters: one clear sentence instead of an empty table. */}
        {data !== null && data.total_rows === 0 && <p className="notice">No sales for these dates and region.</p>}

        {data !== null && data.total_rows > 0 && (
          <>
            <p className="trace-total">
              These {data.total_rows.toLocaleString('en-US')} sales add up to {money(data.total_amount, 2)}.
            </p>

            <div className="table-scroll">
              <table className="data-table trace-table">
                <thead>
                  <tr>
                    <th scope="col">Date</th>
                    <th scope="col">Sale</th>
                    <th scope="col">Product</th>
                    <th scope="col">Region</th>
                    <th scope="col" className="number">Qty</th>
                    <th scope="col" className="number">Unit price</th>
                    <th scope="col" className="number">Amount</th>
                    <th scope="col">Came from</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((sale) => (
                    <tr key={sale.source + sale.record_id}>
                      <th scope="row">{formatDayWithYear(sale.date)}</th>
                      <td>{sale.record_id}</td>
                      <td>{sale.product}</td>
                      <td>{sale.region}</td>
                      <td className="number">{sale.quantity}</td>
                      <td className="number">{money(sale.unit_price, 2)}</td>
                      <td className="number">{money(sale.amount, 2)}</td>
                      <td>
                        {sourceText(sale)}
                        {/* The run that loaded it, smaller, under the source. */}
                        {sale.run && <span className="trace-run">Run of {formatDayTime(sale.run.started_at)}</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Only shown when there is more than one page. The sales are sorted oldest first. */}
            {pageCount > 1 && (
              <nav className="pager" aria-label="Sales pages">
                <button
                  type="button"
                  className="btn btn-small pill-secondary"
                  onClick={() => setPage(page - 1)}
                  disabled={page === 0}
                >
                  Previous
                </button>
                <span className="pager-text">
                  Page {page + 1} of {pageCount}
                </span>
                <button
                  type="button"
                  className="btn btn-small pill-secondary"
                  onClick={() => setPage(page + 1)}
                  disabled={page + 1 >= pageCount}
                >
                  Next
                </button>
              </nav>
            )}
          </>
        )}
      </div>
    </div>
  )
}

export default SalesTracePage
