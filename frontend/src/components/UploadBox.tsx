import { useState } from 'react'
import type { FormEvent } from 'react'
import { uploadCsv, SessionExpiredError } from '../api'
import type { UploadKind, UploadResult } from '../api'
import { CheckIcon, UploadIcon } from './Icons'
import { recall, remember, forget } from '../remember'

type UploadBoxProps = {
  onSessionExpired: () => void
}

// Where the File type choice is kept, so it survives a page refresh.
const KIND_KEY = 'upload_kind'

// The File type chosen last time in this tab, or POS sales if there is none.
function savedKind(): UploadKind {
  if (recall(KIND_KEY, '') === 'feedback') {
    return 'feedback'
  }
  return 'pos_sales'
}

// Where the last upload result is kept, so its message survives a page refresh.
const RESULT_KEY = 'upload_result'

// The last upload result saved in this tab, or null if there is none.
function savedResult(): UploadResult | null {
  const saved = recall(RESULT_KEY, '')
  if (saved === '') {
    return null
  }
  try {
    return JSON.parse(saved)
  } catch {
    // A broken note: ignore it.
    return null
  }
}

// One upload form: pick the kind of file, choose the CSV, upload (US-01 / US-03).
function UploadBox({ onSessionExpired }: UploadBoxProps) {
  const [kind, setKind] = useState<UploadKind>(savedKind())
  const [file, setFile] = useState<File | null>(null)
  const [uploading, setUploading] = useState(false)
  const [result, setResult] = useState<UploadResult | null>(savedResult())
  const [error, setError] = useState('')
  // True while a file is being dragged over the drop area, to highlight it.
  const [dragging, setDragging] = useState(false)
  // Changing this number gives the file input a new key, so React replaces it with an
  // empty one. Without it, choosing the same file again after Remove would do nothing.
  const [inputKey, setInputKey] = useState(0)

  // Shows an upload result (or hides it with null) and saves it for the next refresh.
  // JSON.stringify turns the result into text, because sessionStorage only keeps text.
  function showResult(next: UploadResult | null) {
    setResult(next)
    if (next === null) {
      forget(RESULT_KEY)
    } else {
      remember(RESULT_KEY, JSON.stringify(next))
    }
  }

  // Used by both the "Choose CSV file" button and drag and drop.
  function chooseFile(files: FileList | null) {
    showResult(null)
    setError('')
    const chosen = files && files.length > 0 ? files[0] : null
    // The file picker only offers .csv files, but a dropped file could be anything.
    if (chosen && !chosen.name.toLowerCase().endsWith('.csv')) {
      setFile(null)
      setError(chosen.name + ' is not a CSV file. Choose a file that ends in .csv.')
      return
    }
    setFile(chosen)
  }

  // Forget the chosen file, so another one can be picked.
  function removeFile() {
    setFile(null)
    showResult(null)
    setError('')
    setInputKey(inputKey + 1)
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (file === null) {
      return
    }
    setError('')
    showResult(null)
    setUploading(true)
    try {
      showResult(await uploadCsv(kind, file))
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
    <section>
      <h2 className="section-title">Upload a file</h2>
      <p className="section-intro">Uploaded files are imported the next time the pipeline runs.</p>

      <form className="upload-form" onSubmit={handleSubmit}>
        <div>
          <label className="field-label" htmlFor="upload-kind">
            File type
          </label>
          <select
            id="upload-kind"
            className="input input-select"
            value={kind}
            onChange={(event) => {
              setKind(event.target.value as UploadKind)
              // Remember the choice so a page refresh keeps it.
              remember(KIND_KEY, event.target.value)
              // A new choice starts fresh: hide the old message.
              showResult(null)
              setError('')
            }}
          >
            <option value="pos_sales">POS sales (store transactions)</option>
            <option value="feedback">Customer feedback (survey answers)</option>
          </select>
        </div>

        <div
          className={dragging ? 'dropzone dragging' : 'dropzone'}
          onDragOver={(event) => {
            // Needed so the browser lets us drop here instead of opening the file.
            event.preventDefault()
            setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault()
            setDragging(false)
            chooseFile(event.dataTransfer.files)
          }}
        >
          {/* The real file input is hidden; the label around it is the button people see. */}
          <label className="btn pill-secondary file-button">
            <UploadIcon />
            Choose CSV file
            <input
              key={inputKey}
              type="file"
              accept=".csv"
              className="visually-hidden"
              onChange={(event) => chooseFile(event.target.files)}
            />
          </label>
          {file ? (
            <>
              <span className="dropzone-file">{file.name}</span>
              <button
                type="button"
                className="remove-file"
                onClick={removeFile}
                disabled={uploading}
                aria-label={'Remove ' + file.name}
              >
                Remove
              </button>
            </>
          ) : (
            <span className="dropzone-text">or drag it here</span>
          )}
        </div>

        <div>
          <button type="submit" className="btn pill-primary" disabled={file === null || uploading}>
            {uploading ? 'Uploading…' : 'Upload'}
          </button>
        </div>

        {result && (
          <p className="success-text" role="status">
            <CheckIcon />
            <span>
              <strong>{result.original_filename}:</strong> {result.row_count} rows accepted. They
              will be imported in the next run.
            </span>
          </p>
        )}
        {error && (
          <p className="error-text" role="alert">
            {error}
          </p>
        )}
      </form>
    </section>
  )
}

export default UploadBox
