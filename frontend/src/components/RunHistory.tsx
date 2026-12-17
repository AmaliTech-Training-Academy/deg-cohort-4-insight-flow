import { useEffect, useState } from 'react'
import { listRuns, SessionExpiredError, NotAvailableError } from '../api'
import type { PipelineRun } from '../api'
import { formatDayTime, formatTime, isSameDay } from '../format'

// One short phrase per run for the Result column.
function resultText(run: PipelineRun): string {
  if (run.status === 'reconciled') {
    return 'Done, totals match'
  }
  if (run.status === 'failed') {
    return run.error_message ? 'Failed: ' + run.error_message : 'Failed'
  }
  return 'In progress'
}

// Which colour the Result gets: green when done, red when failed, grey while running.
function resultClass(run: PipelineRun): string {
  if (run.status === 'reconciled') {
    return 'status status-done'
  }
  if (run.status === 'failed') {
    return 'status status-failed'
  }
  return 'status status-running'
}

// Only the time when the run finished on the day it started, e.g. "10:47".
function finishedText(run: PipelineRun): string {
  if (!run.finished_at) {
    return '—'
  }
  return isSameDay(run.started_at, run.finished_at)
    ? formatTime(run.finished_at)
    : formatDayTime(run.finished_at)
}

type RunHistoryProps = {
  onSessionExpired: () => void
  // Goes up by 1 each time a run finishes, so the table loads again.
  version: number
}

// How many runs to show on one page of the table.
const PAGE_SIZE = 5

// Table of past pipeline runs, newest first (US-07).
function RunHistory({ onSessionExpired, version }: RunHistoryProps) {
  const [runs, setRuns] = useState<PipelineRun[]>([])
  const [page, setPage] = useState(0) // 0 = first page (the newest runs)
  const [hasNextPage, setHasNextPage] = useState(false)
  const [loading, setLoading] = useState(true)
  const [notAvailable, setNotAvailable] = useState(false)
  const [error, setError] = useState('')

  // Load one page of the history when the page opens, when the page number
  // changes, and each time `version` changes.
  useEffect(() => {
    // Ask for one more run than we show: if it comes back, there is a next page.
    listRuns(PAGE_SIZE + 1, page * PAGE_SIZE)
      .then((list) => {
        setRuns(list.slice(0, PAGE_SIZE))
        setHasNextPage(list.length > PAGE_SIZE)
      })
      .catch((err) => {
        if (err instanceof SessionExpiredError) {
          onSessionExpired()
        } else if (err instanceof NotAvailableError) {
          setNotAvailable(true)
        } else {
          setError(err instanceof Error ? err.message : 'Could not load the run history.')
        }
      })
      .finally(() => setLoading(false))
  }, [onSessionExpired, version, page])

  if (loading) {
    return <p className="notice">Loading run history…</p>
  }
  if (notAvailable) {
    return <p className="notice">Run history isn't on the server yet.</p>
  }
  if (error) {
    return <p className="error-text">{error}</p>
  }
  if (runs.length === 0 && page === 0) {
    return <p className="notice">No runs yet. Use Run pipeline above to start the first one.</p>
  }

  return (
    <>
      <div className="table-scroll">
        <table className="data-table run-history">
          <thead>
            <tr>
              <th scope="col" style={{ width: '14%' }}>Started</th>
              <th scope="col" style={{ width: '22%' }}>Result</th>
              <th scope="col" className="number" style={{ width: '13%' }}>POS sales rows</th>
              <th scope="col" className="number" style={{ width: '15%' }}>Online orders rows</th>
              <th scope="col" className="number" style={{ width: '12%' }}>Feedback rows</th>
              <th scope="col" className="number" style={{ width: '12%' }}>Inventory rows</th>
              <th scope="col" className="number" style={{ width: '12%' }}>Finished</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((run) => (
              <tr key={run.run_id} className={run.status === 'failed' ? 'row-failed' : undefined}>
                <th scope="row">{formatDayTime(run.started_at)}</th>
                <td className="result">
                  {/* A dot plus words, so the result never depends on colour alone. */}
                  <span className={resultClass(run)}>
                    <span className="status-dot" aria-hidden="true" />
                    {resultText(run)}
                  </span>
                </td>
                <td className="number">{run.pos_sales_rows || 0}</td>
                <td className="number">{run.online_orders_rows || 0}</td>
                <td className="number">{run.feedback_rows || 0}</td>
                <td className="number">{run.inventory_rows || 0}</td>
                <td className="number">{finishedText(run)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Only shown when there is more than one page. */}
      {(page > 0 || hasNextPage) && (
        <nav className="pager" aria-label="Run history pages">
          <button
            type="button"
            className="btn btn-small pill-secondary"
            onClick={() => setPage(page - 1)}
            disabled={page === 0}
          >
            Newer
          </button>
          <span className="pager-text">Page {page + 1}</span>
          <button
            type="button"
            className="btn btn-small pill-secondary"
            onClick={() => setPage(page + 1)}
            disabled={!hasNextPage}
          >
            Older
          </button>
        </nav>
      )}
    </>
  )
}

export default RunHistory
