import { useEffect, useState } from 'react'
import { startRun, getRun, SessionExpiredError } from '../api'
import type { PipelineRun } from '../api'
import { formatDayTime, formatTime, isSameDay } from '../format'

// Statuses that mean "still in progress".
const ACTIVE_STATUSES = ['running', 'ingested', 'validated', 'loaded']

// Check the status every 3 seconds, at most 40 times (2 minutes).
const POLL_EVERY_MS = 3000
const MAX_POLLS = 40

// The five steps of a run, in order, with the status the backend reports for each.
const STEPS = [
  { status: 'running', label: 'Read files' },
  { status: 'ingested', label: 'Store raw data' },
  { status: 'validated', label: 'Clean' },
  { status: 'loaded', label: 'Load' },
  { status: 'reconciled', label: 'Check totals' },
]

// Plain-English sentence for each status.
const STATUS_TEXT: Record<string, string> = {
  running: 'Reading the uploaded files…',
  ingested: 'Raw data stored. Checking it now…',
  validated: 'Data checked and cleaned. Loading it now…',
  loaded: 'Loaded into the warehouse. Checking totals…',
  reconciled: 'Done: the data is in the warehouse and totals match.',
  failed: 'The run failed.',
}

// "Started 16 Dec at 10:45, finished at 10:47."
function timesText(run: PipelineRun): string {
  let text = 'Started ' + formatDayTime(run.started_at, ' at ')
  if (run.finished_at) {
    text += isSameDay(run.started_at, run.finished_at)
      ? ', finished at ' + formatTime(run.finished_at)
      : ', finished ' + formatDayTime(run.finished_at, ' at ')
  }
  return text + '.'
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

  // How many of the five steps the run has reached (0 when failed or unknown).
  const reached = run ? STEPS.findIndex((step) => step.status === run.status) + 1 : 0

  return (
    <section>
      <div className="run-header">
        <h2 className="section-title">Run the pipeline</h2>
        <button
          type="button"
          className="btn pill-primary"
          onClick={handleStart}
          disabled={starting || isActive}
        >
          {starting ? 'Starting…' : 'Run pipeline'}
        </button>
      </div>
      <p className="section-intro">
        A run imports every file uploaded since the last run, plus the online orders feed.
      </p>

      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}

      {run && (
        <div className="run-status">
          {/* role="status" makes screen readers announce each new step. */}
          <p className={run.status === 'failed' ? 'run-sentence failed' : 'run-sentence'} role="status">
            {STATUS_TEXT[run.status] || run.status}
          </p>
          <p className="run-meta">{timesText(run)}</p>

          {reached > 0 && (
            <>
              <div
                className="progress"
                role="progressbar"
                aria-label="Pipeline progress"
                aria-valuemin={0}
                aria-valuemax={STEPS.length}
                aria-valuenow={reached}
                aria-valuetext={'Step ' + reached + ' of ' + STEPS.length + ': ' + STEPS[reached - 1].label}
              >
                <div className="progress-fill" style={{ width: (reached / STEPS.length) * 100 + '%' }} />
              </div>
              <ol className="progress-steps">
                {STEPS.map((step, i) => (
                  <li key={step.status} className={i < reached ? 'reached' : undefined}>
                    {step.label}
                  </li>
                ))}
              </ol>
            </>
          )}

          <p className="run-meta" style={{ marginTop: 20 }}>
            Rows stored: {run.pos_sales_rows || 0} POS sales, {run.online_orders_rows || 0} online
            orders, {run.feedback_rows || 0} feedback answers.
          </p>
          {run.error_message && <p className="error-text">{run.error_message}</p>}
          {isActive && polls >= MAX_POLLS && (
            <p className="run-meta">Still in progress. Open this page again later to check.</p>
          )}
        </div>
      )}
    </section>
  )
}

export default RunPanel
