import { useEffect, useRef, useState } from 'react'
import { startRun, getRun, listRuns, closeRun, RunAlreadyFinishedError, SessionExpiredError } from '../api'
import type { PipelineRun } from '../api'
import { formatDayTime, formatTime, isSameDay } from '../format'
import { recall, remember } from '../remember'
import type { ToastKind } from './Toast'

// Where the id of the run on screen is kept, so it survives a page refresh.
const RUN_KEY = 'run_id'

// Statuses that mean "still in progress".
const ACTIVE_STATUSES = ['running', 'ingested', 'validated', 'loaded']

// Check the status every 3 seconds, at most 40 times (2 minutes).
const POLL_EVERY_MS = 3000
const MAX_POLLS = 40

// A normal run ends in a few seconds. One still going after 10 checks (30 seconds)
// looks stuck, so Close run comes back to free the pipeline for a new run.
const STUCK_AFTER_POLLS = 10

// After Run pipeline is clicked, the page waits this long (empty bar, Close run shown)
// before really starting it, so Close run has time to stop it (like "Undo send").
const START_DELAY_MS = 3000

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
  ingested: 'Raw data stored. Waiting for the cleaning step…',
  validated: 'Data checked and cleaned. Loading it now…',
  loaded: 'Loaded into the warehouse. Checking totals…',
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

// The pop-up message for a run that has just ended.
function endMessage(run: PipelineRun): { text: string; kind: ToastKind } {
  if (run.status === 'reconciled') {
    return { text: 'Run finished: the data is in the warehouse and the totals match.', kind: 'success' }
  }
  if (run.error_message) {
    return { text: 'The run failed: ' + run.error_message, kind: 'error' }
  }
  return { text: 'The run failed.', kind: 'error' }
}

// The progress bar and the five step names under it.
function RunProgress({ reached }: { reached: number }) {
  return (
    <>
      <div
        className="progress"
        role="progressbar"
        aria-label="Pipeline progress"
        aria-valuemin={0}
        aria-valuemax={STEPS.length}
        aria-valuenow={reached}
        aria-valuetext={reached === 0 ? 'Not started yet' : 'Step ' + reached + ' of ' + STEPS.length + ': ' + STEPS[reached - 1].label}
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
  )
}

type RunPanelProps = {
  onSessionExpired: () => void
  onRunFinished: () => void
  // Shows a pop-up message (green for success, red for a problem).
  onNotify: (text: string, kind: ToastKind) => void
}

// Start a pipeline run and follow its status (US-07).
function RunPanel({ onSessionExpired, onRunFinished, onNotify }: RunPanelProps) {
  const [run, setRun] = useState<PipelineRun | null>(null)
  const [polls, setPolls] = useState(0)
  const [starting, setStarting] = useState(false)
  const [closing, setClosing] = useState(false)
  // True from the click until the run has really started (the 3-second wait).
  const [waiting, setWaiting] = useState(false)
  // The timer that will really start the run, kept so Close run can cancel it.
  const startTimer = useRef<number | null>(null)
  // The id of the run whose end was already shown (finished or closed), so each run
  // gets one end message, even when a status check and Close run cross each other.
  const endedRunId = useRef('')
  // True from the Close run click until the close is answered. Status checks stay quiet
  // meanwhile, so the close itself says how the run ended.
  const closingNow = useRef(false)

  const isActive = run !== null && ACTIVE_STATUSES.includes(run.status)

  // Shows a run and saves its id, so a refresh brings the same run back.
  function showRun(next: PipelineRun) {
    setRun(next)
    remember(RUN_KEY, next.run_id)
  }

  // When the page opens, show the run that was on screen before the refresh.
  // If there is none, show the latest run if it is still active,
  // so a run left running from before can be followed or closed.
  useEffect(() => {
    const savedId = recall(RUN_KEY, '')
    listRuns()
      .then((runs) => {
        const saved = runs.find((r) => r.run_id === savedId)
        if (saved) {
          setRun(saved)
        } else if (runs.length > 0 && ACTIVE_STATUSES.includes(runs[0].status)) {
          setRun(runs[0])
          remember(RUN_KEY, runs[0].run_id)
        }
      })
      .catch((err) => {
        if (err instanceof SessionExpiredError) {
          onSessionExpired()
        }
        // Other errors: just show nothing; the Run pipeline button still works.
      })
  }, [onSessionExpired])

  // While the run is active, ask for its status again after 3 seconds.
  // Each answer updates `run`, which runs this effect again: a simple polling loop.
  useEffect(() => {
    if (run === null || !ACTIVE_STATUSES.includes(run.status) || polls >= MAX_POLLS) {
      return
    }
    const timer = setTimeout(() => {
      getRun(run.run_id)
        .then((updated) => {
          // Its end was already shown, or a close is under way: ignore this answer,
          // but keep checking (in case the close is cancelled).
          if (endedRunId.current === updated.run_id || closingNow.current) {
            setPolls(polls + 1)
            return
          }
          setRun(updated)
          setPolls(polls + 1)
          // The run just finished: tell the page (so the history reloads) and pop up a message.
          if (!ACTIVE_STATUSES.includes(updated.status)) {
            endedRunId.current = updated.run_id
            onRunFinished()
            const message = endMessage(updated)
            onNotify(message.text, message.kind)
          }
        })
        .catch((err) => {
          if (err instanceof SessionExpiredError) {
            onSessionExpired()
          } else {
            onNotify(err instanceof Error ? err.message : 'Could not load the run status.', 'error')
          }
        })
    }, POLL_EVERY_MS)

    // If the page closes before the 3 seconds are up, cancel the timer.
    return () => clearTimeout(timer)
  }, [run, polls, onSessionExpired, onRunFinished, onNotify])

  // Run pipeline clicked: show an empty bar with Close run, and really start it 3 seconds later.
  function beginRun() {
    setWaiting(true)
    startTimer.current = window.setTimeout(() => {
      startTimer.current = null
      handleStart()
    }, START_DELAY_MS)
  }

  // Close during the wait: the server was never asked, so just cancel the timer.
  function cancelWaiting() {
    if (startTimer.current !== null) {
      clearTimeout(startTimer.current)
      startTimer.current = null
    }
    setWaiting(false)
    onNotify('Run closed. Nothing was imported.', 'error')
  }

  // Leaving the page during the wait cancels the start: nothing runs by surprise.
  useEffect(() => {
    return () => {
      if (startTimer.current !== null) {
        clearTimeout(startTimer.current)
      }
    }
  }, [])

  async function handleStart() {
    setStarting(true)
    try {
      const started = await startRun()
      setPolls(0)
      const fresh = await getRun(started.run_id)
      showRun(fresh)
      // A very quick run can be over before the first status check.
      if (!ACTIVE_STATUSES.includes(fresh.status)) {
        endedRunId.current = fresh.run_id
        onRunFinished()
        const message = endMessage(fresh)
        onNotify(message.text, message.kind)
      }
    } catch (err) {
      if (err instanceof SessionExpiredError) {
        onSessionExpired()
      } else {
        onNotify(err instanceof Error ? err.message : 'Could not start the run.', 'error')
      }
    } finally {
      setStarting(false)
      setWaiting(false)
    }
  }

  // Stop a stuck run so a new one can start. Asks first, because it can't be undone.
  async function handleClose() {
    if (run === null) {
      return
    }
    closingNow.current = true
    const sure = window.confirm('Close this run? It will be marked as failed so you can start a new one.')
    if (!sure) {
      closingNow.current = false
      return
    }
    setClosing(true)
    try {
      setRun(await closeRun(run.run_id))
      endedRunId.current = run.run_id
      onRunFinished()
      onNotify('Run closed. You can start a new one.', 'error')
    } catch (err) {
      if (err instanceof SessionExpiredError) {
        onSessionExpired()
      } else if (err instanceof RunAlreadyFinishedError) {
        // It finished while the "Close this run?" box was open. Close was clicked, so the
        // message is red, but it says what really happened. Then show the finished run.
        endedRunId.current = run.run_id
        onRunFinished()
        onNotify('Too late to close: the run had already finished, so its data was imported.', 'error')
        getRun(run.run_id)
          .then(setRun)
          .catch(() => {
            // Not shown: the next page visit loads the run again.
          })
      } else {
        onNotify(err instanceof Error ? err.message : 'Could not close the run.', 'error')
      }
    } finally {
      closingNow.current = false
      setClosing(false)
    }
  }

  // Red sentence when the run failed, plain while it runs.
  const sentenceClass = run !== null && run.status === 'failed' ? 'run-sentence failed' : 'run-sentence'

  // How many of the five steps the run has reached (0 when failed or unknown).
  const reached = run ? STEPS.findIndex((step) => step.status === run.status) + 1 : 0


  return (
    <section>
      <div className="run-header">
        <h2 className="section-title">Run the pipeline</h2>
        <div className="run-actions">
          {/* During the wait: the server has not been asked yet, so closing just cancels.
              Greyed for the moment the run is being created, then the normal Close run takes over. */}
          {waiting && !isActive && (
            <button type="button" className="btn pill-secondary" onClick={cancelWaiting} disabled={starting}>
              Close run
            </button>
          )}
          {/* No Close run during a normal run: it would come too late. Only for a stuck one. */}
          {isActive && polls >= STUCK_AFTER_POLLS && (
            <button type="button" className="btn pill-secondary" onClick={handleClose} disabled={closing}>
              {closing ? 'Closing…' : 'Close run'}
            </button>
          )}
          <button
            type="button"
            className="btn pill-primary"
            onClick={beginRun}
            disabled={waiting || isActive}
          >
            Run pipeline
          </button>
        </div>
      </div>
      <p className="section-intro">
        A run imports every file uploaded since the last run, plus the online orders feed.
      </p>

      {waiting && (
        <div className="run-status">
          <p className="run-sentence" role="status">
            Starting the run…
          </p>
          {/* Empty bar: it only starts filling once the run has really started. */}
          <RunProgress reached={0} />
        </div>
      )}

      {run && !waiting && (
        <div className="run-status">
          {/* role="status" makes screen readers announce each new step.
              No sentence once the run is done: the pop-up already said so. */}
          {run.status !== 'reconciled' && (
            <p className={sentenceClass} role="status">
              {STATUS_TEXT[run.status] || run.status}
            </p>
          )}
          <p className="run-meta">{timesText(run)}</p>

          {reached > 0 && <RunProgress reached={reached} />}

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
