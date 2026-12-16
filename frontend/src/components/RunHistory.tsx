import { useEffect, useState } from 'react'
import { listRuns, SessionExpiredError, NotAvailableError } from '../api'
import type { PipelineRun } from '../api'

type RunHistoryProps = {
  onSessionExpired: () => void
}

// Table of past pipeline runs, newest first (US-07).
function RunHistory({ onSessionExpired }: RunHistoryProps) {
  const [runs, setRuns] = useState<PipelineRun[]>([])
  const [loading, setLoading] = useState(true)
  const [notAvailable, setNotAvailable] = useState(false)
  const [error, setError] = useState('')

  // Load the history when the page opens.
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
  }, [onSessionExpired])

  if (loading) {
    return <p>Loading…</p>
  }
  if (notAvailable) {
    return <p className="notice">Run history isn't on the server yet.</p>
  }
  if (error) {
    return <p className="error-text">{error}</p>
  }
  if (runs.length === 0) {
    return <p>No runs yet.</p>
  }

  return (
    <table className="data-table">
      <thead>
        <tr>
          <th>Started</th>
          <th>Status</th>
          <th>POS sales rows</th>
          <th>Online orders rows</th>
          <th>Feedback rows</th>
          <th>Finished</th>
        </tr>
      </thead>
      <tbody>
        {runs.map((run) => (
          <tr key={run.run_id}>
            <td>{new Date(run.started_at).toLocaleString()}</td>
            <td>
              <span className={'status-badge status-' + run.status}>{run.status}</span>
            </td>
            <td>{run.pos_sales_rows || 0}</td>
            <td>{run.online_orders_rows || 0}</td>
            <td>{run.feedback_rows || 0}</td>
            <td>{run.finished_at ? new Date(run.finished_at).toLocaleString() : '—'}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export default RunHistory
