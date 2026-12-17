import { useEffect, useState } from 'react'
import { getLatestRun, SessionExpiredError } from '../api'
import type { PipelineRun } from '../api'
import { formatDayTime } from '../format'
import { recall, remember } from '../remember'

// Check again every minute, so a run that fails in the background shows up without a refresh.
const CHECK_EVERY_MS = 60_000
// The failed run the admin dismissed (kept for this browser tab, like the other notes).
const DISMISSED_KEY = 'dismissedFailedRun'

type FailedRunBannerProps = {
  onView?: () => void // opens Data imports; left out when that page is already open
  onSessionExpired: () => void
}

// Warning at the top of every page when the newest pipeline run failed (admins only).
function FailedRunBanner({ onView, onSessionExpired }: FailedRunBannerProps) {
  const [latest, setLatest] = useState<PipelineRun | null>(null)
  const [dismissed, setDismissed] = useState(recall(DISMISSED_KEY, ''))

  // Ask for the newest run now, then every minute while the page is open.
  useEffect(() => {
    let stopped = false
    function check() {
      getLatestRun()
        .then((run) => {
          if (!stopped) {
            setLatest(run)
          }
        })
        .catch((err) => {
          if (err instanceof SessionExpiredError) {
            onSessionExpired()
          }
          // Any other problem: show no banner. Data imports shows its own errors.
        })
    }
    check()
    const timer = window.setInterval(check, CHECK_EVERY_MS)
    // When the banner goes away (logout, not admin), stop checking.
    return () => {
      stopped = true
      window.clearInterval(timer)
    }
  }, [onSessionExpired])

  // Nothing to say: no runs yet, the newest run did not fail, or it was dismissed.
  if (latest === null || latest.status !== 'failed' || latest.run_id === dismissed) {
    return null
  }
  const failed = latest
  const when = formatDayTime(failed.finished_at ?? failed.started_at, ' at ')

  function dismiss() {
    remember(DISMISSED_KEY, failed.run_id)
    setDismissed(failed.run_id)
  }

  return (
    <div className="container failed-banner-wrap">
      {/* role="alert" makes screen readers read it out as soon as it appears. */}
      <div className="failed-banner" role="alert">
        <p>
          <strong>The last pipeline run failed</strong> ({when}).{' '}
          {failed.error_message ?? 'No details were saved.'}
        </p>
        <div className="failed-banner-actions">
          {onView && (
            <button type="button" className="btn btn-small pill-secondary" onClick={onView}>
              View run history
            </button>
          )}
          <button type="button" className="btn btn-small pill-secondary" onClick={dismiss}>
            Dismiss
          </button>
        </div>
      </div>
    </div>
  )
}

export default FailedRunBanner
