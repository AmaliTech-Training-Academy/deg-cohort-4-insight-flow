import UploadBox from '../components/UploadBox'
import RunPanel from '../components/RunPanel'
import RunHistory from '../components/RunHistory'

type DataImportsPageProps = {
  onSessionExpired: () => void
}

// Admin page: where data comes from, upload CSV files, run the pipeline.
function DataImportsPage({ onSessionExpired }: DataImportsPageProps) {
  return (
    <>
      <h1>Data imports</h1>
      <p className="page-intro">
        Bring new data into InsightFlow. Only admins can see this page.
      </p>

      {/* US-04: the sources are fixed by the backend, so this list is read-only. */}
      <h2>Sources</h2>
      <table className="data-table">
        <thead>
          <tr>
            <th>Source</th>
            <th>How it gets in</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>POS sales</td>
            <td>CSV upload (below)</td>
            <td>Ready</td>
          </tr>
          <tr>
            <td>Customer feedback</td>
            <td>CSV upload (below)</td>
            <td>Ready</td>
          </tr>
          <tr>
            <td>Online orders</td>
            <td>REST API</td>
            <td>Not connected yet</td>
          </tr>
          <tr>
            <td>Inventory</td>
            <td>—</td>
            <td>Not connected yet</td>
          </tr>
        </tbody>
      </table>

      <h2>Upload files</h2>
      <div className="upload-row">
        <UploadBox
          kind="pos_sales"
          title="POS sales"
          description="Store transactions exported from the tills."
          onSessionExpired={onSessionExpired}
        />
        <UploadBox
          kind="feedback"
          title="Customer feedback"
          description="Survey answers with satisfaction scores."
          onSessionExpired={onSessionExpired}
        />
      </div>

      <h2>Run pipeline</h2>
      <RunPanel onSessionExpired={onSessionExpired} />

      <h2>Run history</h2>
      <RunHistory onSessionExpired={onSessionExpired} />
    </>
  )
}

export default DataImportsPage
