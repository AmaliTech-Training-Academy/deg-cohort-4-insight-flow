import { useState } from 'react'
import type { FormEvent } from 'react'
import { uploadCsv, SessionExpiredError } from '../api'
import type { UploadKind, UploadResult } from '../api'

type UploadBoxProps = {
  onSessionExpired: () => void
}

// One upload form: pick the kind of file, choose the CSV, upload (US-01 / US-03).
function UploadBox({ onSessionExpired }: UploadBoxProps) {
  const [kind, setKind] = useState<UploadKind>('pos_sales')
  const [file, setFile] = useState<File | null>(null)
  const [uploading, setUploading] = useState(false)
  const [result, setResult] = useState<UploadResult | null>(null)
  const [error, setError] = useState('')

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (file === null) {
      return
    }
    setError('')
    setResult(null)
    setUploading(true)
    try {
      setResult(await uploadCsv(kind, file))
    } catch (err) {
      if (err instanceof SessionExpiredError) {
        onSessionExpired()
      } else {
        setError(err instanceof Error ? err.message : 'The upload failed.')
      }
    } finally {
      setUploading(false)
    }
  }

  return (
    <form className="upload-box" onSubmit={handleSubmit}>
      <label className="upload-label">
        File type
        <select
          value={kind}
          onChange={(event) => {
            setKind(event.target.value as UploadKind)
            // A new choice starts fresh: hide the old message.
            setResult(null)
            setError('')
          }}
        >
          <option value="pos_sales">POS sales (store transactions)</option>
          <option value="feedback">Customer feedback (survey answers)</option>
        </select>
      </label>

      <input
        type="file"
        accept=".csv"
        onChange={(event) => {
          const files = event.target.files
          setFile(files && files.length > 0 ? files[0] : null)
        }}
      />
      <button type="submit" disabled={file === null || uploading}>
        {uploading ? 'Uploading…' : 'Upload'}
      </button>

      {result && (
        <p className="success-text">
          ✓ {result.original_filename}: {result.row_count} rows accepted. They will be
          imported on the next run.
        </p>
      )}
      {error && <p className="error-text">{error}</p>}
    </form>
  )
}

export default UploadBox
