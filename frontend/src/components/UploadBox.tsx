import { useState } from 'react'
import type { FormEvent } from 'react'
import { uploadCsv, DuplicateUploadError, SessionExpiredError } from '../api'
import type { UploadKind } from '../api'
import { UploadIcon } from './Icons'
import { recall, remember } from '../remember'
import type { ToastKind } from './Toast'

type UploadBoxProps = {
  onSessionExpired: () => void
  // Shows a pop-up message (green for success, red for a problem).
  onNotify: (text: string, kind: ToastKind) => void
  // Whether each upload source is switched on in the Sources table (US-04).
  posOn: boolean
  feedbackOn: boolean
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

// One upload form: pick the kind of file, choose the CSV, upload (US-01 / US-03).
function UploadBox({ onSessionExpired, onNotify, posOn, feedbackOn }: UploadBoxProps) {
  const [kind, setKind] = useState<UploadKind>(savedKind())
  const [file, setFile] = useState<File | null>(null)
  const [uploading, setUploading] = useState(false)
  // True once the chosen file was uploaded: its name stays, but it can't be sent again.
  const [uploaded, setUploaded] = useState(false)
  // True while a file is being dragged over the drop area, to highlight it.
  const [dragging, setDragging] = useState(false)
  // Changing this number gives the file input a new key, so React replaces it with an
  // empty one. Without it, choosing the same file again after Remove would do nothing.
  const [inputKey, setInputKey] = useState(0)

  // The type really used: if the chosen one is switched off, use the other one (if that is on).
  let shownKind: UploadKind = kind
  if (kind === 'pos_sales' && !posOn && feedbackOn) {
    shownKind = 'feedback'
  }
  if (kind === 'feedback' && !feedbackOn && posOn) {
    shownKind = 'pos_sales'
  }
  // Both switched off: nothing can be uploaded.
  const allOff = !posOn && !feedbackOn

  // Used by both the "Choose CSV file" button and drag and drop.
  function chooseFile(files: FileList | null) {
    const chosen = files && files.length > 0 ? files[0] : null
    // The file picker only offers .csv files, but a dropped file could be anything.
    if (chosen && !chosen.name.toLowerCase().endsWith('.csv')) {
      setFile(null)
      onNotify(chosen.name + ' is not a CSV file. Choose a file that ends in .csv.', 'error')
      return
    }
    setFile(chosen)
    setUploaded(false)
  }

  // Forget the chosen file, so another one can be picked.
  function removeFile() {
    setFile(null)
    setUploaded(false)
    setInputKey(inputKey + 1)
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (file === null) {
      return
    }
    setUploading(true)
    try {
      const result = await uploadCsv(shownKind, file)
      onNotify(
        result.original_filename + ': ' + result.row_count + ' rows accepted. They will be imported in the next run.',
        'success',
      )
      // Keep the name in the box, marked as uploaded, so people see what they sent.
      setUploaded(true)
    } catch (err) {
      if (err instanceof SessionExpiredError) {
        onSessionExpired()
      } else if (err instanceof DuplicateUploadError) {
        // Already uploaded: a warning, not an error. Empty the box, as after a good upload.
        onNotify(err.message, 'warning')
        removeFile()
      } else {
        onNotify(err instanceof Error ? err.message : 'The upload failed.', 'error')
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
            value={shownKind}
            disabled={allOff}
            onChange={(event) => {
              setKind(event.target.value as UploadKind)
              // Remember the choice so a page refresh keeps it.
              remember(KIND_KEY, event.target.value)
            }}
          >
            {/* A switched-off source is greyed out and can't be picked. */}
            <option value="pos_sales" disabled={!posOn}>
              POS sales (store transactions){posOn ? '' : ' — switched off'}
            </option>
            <option value="feedback" disabled={!feedbackOn}>
              Customer feedback (survey answers){feedbackOn ? '' : ' — switched off'}
            </option>
          </select>
          {allOff && (
            <p className="notice upload-off">Both upload sources are switched off. Turn one on in Sources above.</p>
          )}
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
            if (!allOff) {
              chooseFile(event.dataTransfer.files)
            }
          }}
        >
          {/* The real file input is hidden; the label around it is the button people see. */}
          <label className={allOff ? 'btn pill-secondary file-button is-disabled' : 'btn pill-secondary file-button'}>
            <UploadIcon />
            Choose CSV file
            <input
              key={inputKey}
              type="file"
              accept=".csv"
              className="visually-hidden"
              disabled={allOff}
              onChange={(event) => chooseFile(event.target.files)}
            />
          </label>
          {file ? (
            <>
              <span className="dropzone-file">{file.name}</span>
              {uploaded && <span className="uploaded-tag">Uploaded</span>}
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
          <button type="submit" className="btn pill-primary" disabled={file === null || uploading || uploaded || allOff}>
            {uploading ? 'Uploading…' : 'Upload'}
          </button>
        </div>

      </form>
    </section>
  )
}

export default UploadBox
