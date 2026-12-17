import { useCallback, useEffect, useState } from 'react'
import UploadBox from '../components/UploadBox'
import RunPanel from '../components/RunPanel'
import RunHistory from '../components/RunHistory'
import Toast from '../components/Toast'
import type { ToastKind } from '../components/Toast'
import { listSources, SessionExpiredError } from '../api'
import type { Source } from '../api'
import { formatDayTime } from '../format'

// US-04: the sources are fixed by the backend, so this list is read-only.
// "key" is the backend's name for the source.
// "status" is only used until the backend answers (or if it can't).
// "ready" = working, "setup" = needs work on the server, "off" = not connected,
// "disabled" = an admin switched it off, so runs skip it.
const SOURCES = [
  { key: 'pos_csv', name: 'POS sales', how: 'CSV upload, below', status: 'ready' },
  { key: 'feedback_csv', name: 'Customer feedback', how: 'CSV upload, below', status: 'ready' },
  { key: 'orders_api', name: 'Online orders', how: 'Orders feed, read automatically during each run', status: 'setup' },
  { key: 'inventory_db', name: 'Inventory', how: 'Stock database, read automatically during each run', status: 'off' },
]

const STATUS_TEXT: Record<string, string> = {
  ready: 'Ready',
  setup: 'Needs server setup',
  off: 'Not connected yet',
  disabled: 'Off: runs skip it',
}

type DataImportsPageProps = {
  onSessionExpired: () => void
}

// Admin page: where data comes from, upload CSV files, run the pipeline.
function DataImportsPage({ onSessionExpired }: DataImportsPageProps) {
  // What the server says about each source, filed by name, e.g. fromServer['inventory_db'].
  // Empty until it answers.
  const [fromServer, setFromServer] = useState<Record<string, Source>>({})

  // Goes up by 1 each time a run finishes; the history reloads when it changes.
  const [historyVersion, setHistoryVersion] = useState(0)

  // useCallback keeps the same function between renders,
  // so the run box's polling timer isn't restarted for nothing.
  const refreshHistory = useCallback(() => {
    setHistoryVersion((current) => current + 1)
  }, [])

  // The pop-up message on screen, or null. `id` is new for every message,
  // so the same text twice in a row still restarts the timer.
  const [toast, setToast] = useState<{ id: number; text: string; kind: ToastKind } | null>(null)

  const notify = useCallback((text: string, kind: ToastKind) => {
    setToast({ id: Date.now(), text: text, kind: kind })
  }, [])

  const closeToast = useCallback(() => {
    setToast(null)
  }, [])

  useEffect(() => {
    let ignore = false
    listSources()
      .then((sources) => {
        if (ignore) {
          return
        }
        const answer: Record<string, Source> = {}
        for (const source of sources) {
          answer[source.name] = source
        }
        setFromServer(answer)
      })
      .catch((err) => {
        if (!ignore && err instanceof SessionExpiredError) {
          onSessionExpired()
        }
        // Any other error: keep the typed-in statuses.
      })
    return () => {
      ignore = true
    }
  }, [onSessionExpired])

  // The backend's answer wins; otherwise the typed-in status.
  // A source that is switched off says so, even if it is set up.
  function statusOf(source: { key: string; status: string }): string {
    const server = fromServer[source.key]
    if (server === undefined) {
      return source.status
    }
    if (!server.enabled) {
      return 'disabled'
    }
    return server.configured ? 'ready' : 'setup'
  }

  // "Changed by admin@amalitech.com on 17 Dec at 16:49", or '' if nobody changed it here.
  function changedText(key: string): string {
    const server = fromServer[key]
    if (server === undefined || server.updated_by === null || server.updated_at === null) {
      return ''
    }
    return 'Changed by ' + server.updated_by + ' on ' + formatDayTime(server.updated_at, ' at ')
  }

  return (
    <div className="page">
      <div className="container page-hero">
        <h1 className="page-title">Data imports</h1>
        <p className="page-intro">Bring new data into InsightFlow. Only admins can see this page.</p>
      </div>

      <div className="container page-imports">
        <section className="imports-section">
          <h2 className="section-title table-title">Sources</h2>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col" style={{ width: '26%' }}>Source</th>
                  <th scope="col" style={{ width: '46%' }}>How it gets in</th>
                  <th scope="col" style={{ width: '28%' }}>Status</th>
                </tr>
              </thead>
              <tbody>
                {SOURCES.map((source) => {
                  const status = statusOf(source)
                  const changed = changedText(source.key)
                  // Grey out sources that are not connected or switched off.
                  const muted = status === 'off' || status === 'disabled' ? 'muted' : undefined
                  return (
                    <tr key={source.key}>
                      <th scope="row" className={muted}>
                        {source.name}
                      </th>
                      <td className={muted}>{source.how}</td>
                      <td>
                        {/* A dot plus words, so the status never depends on colour alone. */}
                        <span className={'status status-' + status}>
                          <span className="status-dot" aria-hidden="true" />
                          {STATUS_TEXT[status]}
                        </span>
                        {changed !== '' && <span className="source-changed">{changed}</span>}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </section>

        <div className="imports-pair">
          <UploadBox onSessionExpired={onSessionExpired} onNotify={notify} />
          <RunPanel onSessionExpired={onSessionExpired} onRunFinished={refreshHistory} onNotify={notify} />
        </div>

        <section className="imports-history">
          <h2 className="section-title table-title">Run history</h2>
          <RunHistory onSessionExpired={onSessionExpired} version={historyVersion} />
        </section>
      </div>

      {/* Bottom-right corner. The key makes each new message a fresh toast with its own timer. */}
      <div className="toast-area">
        {toast && <Toast key={toast.id} text={toast.text} kind={toast.kind} onClose={closeToast} />}
      </div>
    </div>
  )
}

export default DataImportsPage
