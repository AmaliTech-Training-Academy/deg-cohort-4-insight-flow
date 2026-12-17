import { useCallback, useEffect, useState } from 'react'
import UploadBox from '../components/UploadBox'
import RunPanel from '../components/RunPanel'
import RunHistory from '../components/RunHistory'
import Toast from '../components/Toast'
import SourceAddressForm from '../components/SourceAddressForm'
import type { ToastKind } from '../components/Toast'
import { listSources, setSourceEnabled, SessionExpiredError } from '../api'
import type { Source } from '../api'
import { formatDayTime } from '../format'

// US-04: the four sources are fixed by the backend; admins can switch each one on or off.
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
  checking: 'Checking…',
}

type DataImportsPageProps = {
  onSessionExpired: () => void
}

// Admin page: where data comes from, upload CSV files, run the pipeline.
function DataImportsPage({ onSessionExpired }: DataImportsPageProps) {
  // What the server says about each source, filed by name, e.g. fromServer['inventory_db'].
  // Empty until it answers.
  const [fromServer, setFromServer] = useState<Record<string, Source>>({})
  // False until the server has answered (or failed), so no old status flashes first.
  const [checked, setChecked] = useState(false)

  // The source whose switch is being saved right now, so its switch waits. '' = none.
  const [switching, setSwitching] = useState('')

  // The source whose address form is open, e.g. 'inventory_db'. '' = no form.
  const [editing, setEditing] = useState('')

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
        setChecked(true)
      })
      .catch((err) => {
        if (ignore) {
          return
        }
        if (err instanceof SessionExpiredError) {
          onSessionExpired()
        }
        // Any other error: show the typed-in statuses.
        setChecked(true)
      })
    return () => {
      ignore = true
    }
  }, [onSessionExpired])

  // The backend's answer wins; otherwise the typed-in status.
  // A source that is switched off says so, even if it is set up.
  function statusOf(source: { key: string; status: string }): string {
    if (!checked) {
      return 'checking'
    }
    const server = fromServer[source.key]
    if (server === undefined) {
      return source.status
    }
    if (!server.enabled) {
      return 'disabled'
    }
    return server.configured ? 'ready' : 'setup'
  }

  // Put the backend's updated source in place of the old one, so only its row changes.
  // Object.assign copies the old list into a new {}: React needs a new object to see the change.
  function replaceSource(updated: Source) {
    setFromServer((current) => {
      const next: Record<string, Source> = Object.assign({}, current)
      next[updated.name] = updated
      return next
    })
  }

  // Flip a source on or off. The backend answers with the updated source,
  // so only that row changes.
  async function toggleSource(key: string, name: string) {
    const server = fromServer[key]
    if (server === undefined) {
      return
    }
    const turnOn = !server.enabled
    setSwitching(key)
    try {
      replaceSource(await setSourceEnabled(key, turnOn))
      if (turnOn) {
        notify(name + ' is on. The next run will read it.', 'success')
      } else {
        notify(name + ' is off. Runs will skip it until you turn it back on.', 'success')
      }
    } catch (err) {
      if (err instanceof SessionExpiredError) {
        onSessionExpired()
      } else {
        notify(err instanceof Error ? err.message : 'Could not change the source.', 'error')
      }
    } finally {
      setSwitching('')
    }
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
                  <th scope="col" style={{ width: '22%' }}>Source</th>
                  <th scope="col" style={{ width: '38%' }}>How it gets in</th>
                  <th scope="col" style={{ width: '26%' }}>Status</th>
                  <th scope="col" style={{ width: '14%' }}>On / Off</th>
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
                      <td className={muted}>
                        {source.how}
                        {/* An address an admin set here (never a secret). */}
                        {fromServer[source.key] !== undefined && fromServer[source.key].address !== null && (
                          <span className="source-changed">Address set here: {fromServer[source.key].address}</span>
                        )}
                        {/* Only if this server allows changing the address. */}
                        {fromServer[source.key] !== undefined && fromServer[source.key].address_editable && (
                          <button type="button" className="text-link source-address-link" onClick={() => setEditing(source.key)}>
                            Change address
                          </button>
                        )}
                      </td>
                      <td>
                        {/* A dot plus words, so the status never depends on colour alone. */}
                        <span className={'status status-' + status}>
                          <span className="status-dot" aria-hidden="true" />
                          {STATUS_TEXT[status]}
                        </span>
                        {changed !== '' && <span className="source-changed">{changed}</span>}
                      </td>
                      <td>
                        {/* Only once the backend has answered: we need its on/off value. */}
                        {fromServer[source.key] !== undefined && (
                          <button
                            type="button"
                            role="switch"
                            className="switch"
                            aria-checked={fromServer[source.key].enabled}
                            aria-label={source.name}
                            onClick={() => toggleSource(source.key, source.name)}
                            disabled={switching === source.key}
                          >
                            <span className="switch-track" aria-hidden="true">
                              <span className="switch-knob" />
                            </span>
                            {fromServer[source.key].enabled ? 'On' : 'Off'}
                          </button>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          {/* The address form, under the table, for the source being edited. */}
          {editing !== '' && fromServer[editing] !== undefined && (
            <SourceAddressForm
              key={editing}
              source={fromServer[editing]}
              name={editing === 'orders_api' ? 'Online orders' : 'Inventory'}
              onSaved={replaceSource}
              onClose={() => setEditing('')}
              onNotify={notify}
              onSessionExpired={onSessionExpired}
            />
          )}
        </section>

        <div className="imports-pair">
          <UploadBox
            onSessionExpired={onSessionExpired}
            onNotify={notify}
            // Until the backend answers, treat both as on.
            posOn={fromServer['pos_csv'] === undefined || fromServer['pos_csv'].enabled}
            feedbackOn={fromServer['feedback_csv'] === undefined || fromServer['feedback_csv'].enabled}
          />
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
