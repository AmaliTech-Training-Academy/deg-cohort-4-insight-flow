import { useEffect } from 'react'
import { CheckIcon } from './Icons'

export type ToastKind = 'success' | 'error'

type ToastProps = {
  text: string
  kind: ToastKind
  // Called when the time is up, or when the × is clicked.
  onClose: () => void
}

// A short message in the corner that goes away by itself.
// Errors stay longer than successes, so they are harder to miss.
function Toast({ text, kind, onClose }: ToastProps) {
  useEffect(() => {
    const timer = setTimeout(onClose, kind === 'error' ? 7000 : 4000)
    // If the toast goes away early (× clicked, or a newer message), cancel the timer.
    return () => clearTimeout(timer)
  }, [kind, onClose])

  return (
    <div className={'toast toast-' + kind} role={kind === 'error' ? 'alert' : 'status'}>
      {kind === 'success' && <CheckIcon />}
      <span className="toast-text">{text}</span>
      <button type="button" className="toast-close" onClick={onClose} aria-label="Close message">
        ×
      </button>
    </div>
  )
}

export default Toast
