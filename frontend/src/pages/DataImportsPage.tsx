import UploadBox from '../components/UploadBox'
import RunPanel from '../components/RunPanel'
import RunHistory from '../components/RunHistory'

// US-04: the sources are fixed by the backend, so this list is read-only.
// "ready" = working, "setup" = needs work on the server, "off" = not connected.
const SOURCES = [
  { name: 'POS sales', how: 'CSV upload, below', status: 'ready' },
  { name: 'Customer feedback', how: 'CSV upload, below', status: 'ready' },
  { name: 'Online orders', how: 'Orders feed, read automatically during each run', status: 'setup' },
  { name: 'Inventory', how: '—', status: 'off' },
]

const STATUS_TEXT: Record<string, string> = {
  ready: 'Ready',
  setup: 'Needs server setup',
  off: 'Not connected yet',
}

type DataImportsPageProps = {
  onSessionExpired: () => void
}

// Admin page: where data comes from, upload CSV files, run the pipeline.
function DataImportsPage({ onSessionExpired }: DataImportsPageProps) {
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
                {SOURCES.map((source) => (
                  <tr key={source.name}>
                    <th scope="row" className={source.status === 'off' ? 'muted' : undefined}>
                      {source.name}
                    </th>
                    <td className={source.status === 'off' ? 'muted' : undefined}>{source.how}</td>
                    <td>
                      {/* A dot plus words, so the status never depends on colour alone. */}
                      <span className={'status status-' + source.status}>
                        <span className="status-dot" aria-hidden="true" />
                        {STATUS_TEXT[source.status]}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <div className="imports-pair">
          <UploadBox onSessionExpired={onSessionExpired} />
          <RunPanel onSessionExpired={onSessionExpired} />
        </div>

        <section className="imports-history">
          <h2 className="section-title table-title">Run history</h2>
          <RunHistory onSessionExpired={onSessionExpired} />
        </section>
      </div>
    </div>
  )
}

export default DataImportsPage
