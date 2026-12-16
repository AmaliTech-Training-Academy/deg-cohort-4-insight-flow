import { useEffect, useState } from 'react'
import { startRun, getRun, SessionExpiredError } from '../api'
import type { PipelineRun } from '../api'

// Statuses that mean "still in progress".
const ACTIVE_STATUSES = ['running', 'ingested', 'validated', 'loaded']

// Check the status every 3 seconds, at most 40 times (2 minutes).
const POLL_EVERY_MS = 3000
const MAX_POLLS = 40

// Plain-English text for each status.
const STATUS_TEXT: Record<string, string> = {
  running: 'Running: reading the uploaded files…',
  ingested: 'Ingested: raw data stored, waiting for validation',
  validated: 'Validated: data cleaned, waiting to load',
  loaded: 'Loaded into the warehouse, checking totals',
  reconciled: 'Done: data is in the warehouse and totals match',
  failed: 'Failed',
}

type RunPanelProps = {
  onSessionExpired: () => void
}

// Start a pipeline run and follow its status (US-07).
function RunPanel({ onSessionExpired }: RunPanelProps) {
  const [run, setRun] = useState<PipelineRun | null>(null)
  const [polls, setPolls] = useState(0)
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState('')

  const isActive = run !== null && ACTIVE_STATUSES.includes(run.status)

  // While the run is active, ask for its status again after 3 seconds.
  // Each answer updates `run`, which runs this effect again: a simple polling loop.
  useEffect(() => {
    if (run === null || !ACTIVE_STATUSES.includes(run.status) || polls >= MAX_POLLS) {
      return
    }
    const timer = setTimeout(() => {
      getRun(run.run_id)
        .then((updated) => {
          setRun(updated)
          setPolls(polls + 1)
        })
        .catch((err) => {
          if (err instanceof SessionExpiredError) {
            onSessionExpired()
          } else {
            setError(err instanceof Error ? err.message : 'Could not load the run status.')
          }
        })
    }, POLL_EVERY_MS)

    // If the page closes before the 3 seconds are up, cancel the timer.
    return () => clearTimeout(timer)
  }, [run, polls, onSessionExpired])

  async function handleStart() {
    setError('')
    setStarting(true)
    try {
      const started = await startRun()
      setPolls(0)
      setRun(await getRun(started.run_id))
    } catch (err) {
      if (err instanceof SessionExpiredError) {
        onSessionExpired()
      } else {
        setError(err instanceof Error ? err.message : 'Could not start the run.')
      }
    } finally {
      setStarting(false)
    }
  }

  return (
    <div className="run-panel">
      <p className="upload-description">
        A run imports every file uploaded since the last run, plus the online orders feed.
      </p>
      <button className="run-button" onClick={handleStart} disabled={starting || isActive}>
        {starting ? 'Starting…' : 'Run pipeline'}
      </button>

      {error && <p className="error-text">{error}</p>}

      {run && (
        <div className="run-status">
          <p>
            <span className={'status-badge status-' + run.status}>{run.status}</span>{' '}
            {STATUS_TEXT[run.status] || run.status}
          </p>
          <p className="upload-description">
            Started {new Date(run.started_at).toLocaleString()}
            {run.finished_at && ' · finished ' + new Date(run.finished_at).toLocaleString()}
          </p>
          <p className="upload-description">
            Rows stored: POS sales {run.pos_sales_rows || 0} · online orders{' '}
            {run.online_orders_rows || 0} · feedback {run.feedback_rows || 0}
          </p>
          {run.error_message && <p className="error-text">{run.error_message}</p>}
          {isActive && polls >= MAX_POLLS && (
            <p className="upload-description">
              Still in progress. Open this page again later to check.
            </p>
          )}
        </div>
      )}
    </div>
  )
}

export default RunPanel
