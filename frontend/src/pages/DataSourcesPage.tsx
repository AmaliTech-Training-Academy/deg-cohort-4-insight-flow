import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import {
  listSources,
  createSource,
  SessionExpiredError,
  NotAvailableError,
} from '../api'
import type { DataSource } from '../api'

type DataSourcesPageProps = {
  onSessionExpired: () => void
}

// Admin page: see and add the places InsightFlow gets data from (US-04).
function DataSourcesPage({ onSessionExpired }: DataSourcesPageProps) {
  const [sources, setSources] = useState<DataSource[]>([])
  const [loading, setLoading] = useState(true)
  const [notAvailable, setNotAvailable] = useState(false)
  const [error, setError] = useState('')

  // The "add a source" form.
  const [name, setName] = useState('')
  const [type, setType] = useState('csv')
  const [saving, setSaving] = useState(false)

  // Turns an error from the form into the right message (or sends the user back to login).
  function handleError(err: unknown) {
    if (err instanceof SessionExpiredError) {
      onSessionExpired()
    } else if (err instanceof NotAvailableError) {
      setNotAvailable(true)
    } else {
      setError(err instanceof Error ? err.message : 'Something went wrong.')
    }
  }

  // Load the list when the page opens.
  useEffect(() => {
    listSources()
      .then((list) => setSources(list))
      .catch((err) => {
        if (err instanceof SessionExpiredError) {
          onSessionExpired()
        } else if (err instanceof NotAvailableError) {
          setNotAvailable(true)
        } else {
          setError(err instanceof Error ? err.message : 'Something went wrong.')
        }
      })
      .finally(() => setLoading(false))
  }, [onSessionExpired]) // re-run only if this function changes

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setError('')
    setSaving(true)
    try {
      const created = await createSource(name.trim(), type)
      setSources([...sources, created]) // the old list plus the new source
      setName('')
    } catch (err) {
      handleError(err)
    } finally {
      setSaving(false)
    }
  }

  return (
    <>
      <h1>Data sources</h1>
      <p className="page-intro">
        Where InsightFlow gets its data from. Only admins can see and change this page.
      </p>

      {notAvailable && (
        <p className="notice">
          The ingestion API isn't on the server yet. This page will work once it's released.
        </p>
      )}
      {error && <p className="error-text">{error}</p>}

      <form className="inline-form" onSubmit={handleSubmit}>
        <label>
          Name
          <input
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="e.g. Kigali store POS"
            required
          />
        </label>
        <label>
          Type
          <select value={type} onChange={(event) => setType(event.target.value)}>
            <option value="csv">CSV upload</option>
            <option value="api">REST API</option>
            <option value="database">Database</option>
          </select>
        </label>
        <button type="submit" disabled={saving || notAvailable}>
          {saving ? 'Adding…' : 'Add source'}
        </button>
      </form>

      {loading && <p>Loading…</p>}
      {!loading && !notAvailable && sources.length === 0 && <p>No data sources yet.</p>}

      {sources.length > 0 && (
        <table className="data-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Name</th>
              <th>Type</th>
            </tr>
          </thead>
          <tbody>
            {sources.map((source) => (
              <tr key={source.id}>
                <td>{source.id}</td>
                <td>{source.name}</td>
                <td>{source.type}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}

export default DataSourcesPage
