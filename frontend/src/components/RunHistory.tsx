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

// Table of past pipeline runs, newest first (US-07).
function RunHistory({ onSessionExpired, version }: RunHistoryProps) {
  const [runs, setRuns] = useState<PipelineRun[]>([])
  const [loading, setLoading] = useState(true)
  const [notAvailable, setNotAvailable] = useState(false)
  const [error, setError] = useState('')

  // Load the history when the page opens, and again each time `version` changes.
  useEffect(() => {
    listRuns()
      .then((list) => setRuns(list))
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
  }, [onSessionExpired, version])

  if (loading) {
    return <p className="notice">Loading run history…</p>
  }
  if (notAvailable) {
    return <p className="notice">Run history isn't on the server yet.</p>
  }
  if (error) {
    return <p className="error-text">{error}</p>
  }
  if (runs.length === 0) {
    return <p className="notice">No runs yet. Use Run pipeline above to start the first one.</p>
  }

  return (
    <div className="table-scroll">
      <table className="data-table run-history">
        <thead>
          <tr>
            <th scope="col" style={{ width: '16%' }}>Started</th>
            <th scope="col" style={{ width: '24%' }}>Result</th>
            <th scope="col" className="number" style={{ width: '14%' }}>POS sales rows</th>
            <th scope="col" className="number" style={{ width: '16%' }}>Online orders rows</th>
            <th scope="col" className="number" style={{ width: '14%' }}>Feedback rows</th>
            <th scope="col" className="number" style={{ width: '16%' }}>Finished</th>
          </tr>
        </thead>
        <tbody>
          {runs.map((run) => (
            <tr key={run.run_id} className={run.status === 'failed' ? 'row-failed' : undefined}>
              <th scope="row">{formatDayTime(run.started_at)}</th>
              <td className="result">{resultText(run)}</td>
              <td className="number">{run.pos_sales_rows || 0}</td>
              <td className="number">{run.online_orders_rows || 0}</td>
              <td className="number">{run.feedback_rows || 0}</td>
              <td className="number">{finishedText(run)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default RunHistory
