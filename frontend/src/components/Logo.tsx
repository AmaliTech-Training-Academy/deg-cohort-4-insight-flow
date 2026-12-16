import { useId } from 'react'

// The InsightFlow logo: a blue "i" whose dot is a glowing orange spark (the insight),
// followed by the name.
function Logo() {
  // Each logo on the page needs its own gradient ids, so we build them from useId.
  // useId can contain characters that break url(#...), so keep letters and digits only.
  const id = useId().replace(/[^a-zA-Z0-9]/g, '')
  const stemId = 'logo-stem-' + id
  const dotId = 'logo-dot-' + id

  return (
    <span className="brand">
      <svg width="30" height="30" viewBox="0 0 40 40" aria-hidden="true" className="brand-mark">
        <defs>
          <linearGradient id={stemId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#2F6BFF" />
            <stop offset="1" stopColor="#1C3F8F" />
          </linearGradient>
          <radialGradient id={dotId} cx="0.35" cy="0.35" r="0.75">
            <stop offset="0" stopColor="#FFFFFF" />
            <stop offset="0.35" stopColor="#FFC8A8" />
            <stop offset="1" stopColor="#E8703F" />
          </radialGradient>
        </defs>
        <rect x="14" y="16" width="12" height="21" rx="6" fill={'url(#' + stemId + ')'} />
        <circle cx="20" cy="7.5" r="6.5" fill={'url(#' + dotId + ')'} />
      </svg>
      InsightFlow
    </span>
  )
}

export default Logo
