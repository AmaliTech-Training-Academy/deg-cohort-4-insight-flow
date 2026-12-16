import type { CSSProperties } from 'react'

// Soft, blurred clouds of blue, white and orange that sit behind the top of a page.
// They are only decoration, so screen readers skip them (aria-hidden).
//
// "tall"  - behind the header and the summary on the Overview page
// "short" - behind the header and the page title on the Data imports page
// "panel" - fills the coloured half of the login page

type AuroraVariant = 'tall' | 'short' | 'panel'

type Blob = {
  style: CSSProperties
  color: string
  opacity: number
  blur: number
}

const BLOBS: Record<AuroraVariant, Blob[]> = {
  tall: [
    { style: { left: '-9%', top: -240, width: 600, height: 480 }, color: '#2F6BFF', opacity: 0.55, blur: 80 },
    { style: { right: '-10%', top: -220, width: 600, height: 480 }, color: '#FF8A5B', opacity: 0.55, blur: 80 },
    { style: { left: '-6%', top: 300, width: 440, height: 340 }, color: '#5B8CFF', opacity: 0.35, blur: 80 },
    { style: { right: '5%', top: 250, width: 380, height: 300 }, color: '#D97757', opacity: 0.4, blur: 80 },
    { style: { left: '22%', top: 140, width: 500, height: 380 }, color: '#8EC5FF', opacity: 0.6, blur: 80 },
    { style: { left: '56%', top: 190, width: 540, height: 380 }, color: '#FFC8A8', opacity: 0.75, blur: 80 },
    { style: { left: '36%', top: -10, width: 640, height: 260 }, color: '#FFFFFF', opacity: 0.95, blur: 70 },
  ],
  short: [
    { style: { left: '-8%', top: -200, width: 520, height: 380 }, color: '#2F6BFF', opacity: 0.5, blur: 70 },
    { style: { right: '-8%', top: -180, width: 520, height: 380 }, color: '#FF8A5B', opacity: 0.5, blur: 70 },
    { style: { left: '24%', top: 90, width: 420, height: 260 }, color: '#8EC5FF', opacity: 0.55, blur: 70 },
    { style: { left: '58%', top: 110, width: 460, height: 260 }, color: '#FFC8A8', opacity: 0.7, blur: 70 },
    { style: { left: '38%', top: -40, width: 560, height: 220 }, color: '#FFFFFF', opacity: 0.95, blur: 60 },
  ],
  panel: [
    { style: { left: '-22%', top: '-12%', width: 560, height: 560 }, color: '#2F6BFF', opacity: 0.7, blur: 90 },
    { style: { right: '-28%', bottom: '-16%', width: 600, height: 560 }, color: '#FF8A5B', opacity: 0.72, blur: 90 },
    { style: { left: '-12%', bottom: '4%', width: 440, height: 420 }, color: '#FFC8A8', opacity: 0.8, blur: 90 },
    { style: { right: '-6%', top: '6%', width: 340, height: 320 }, color: '#D97757', opacity: 0.45, blur: 90 },
    { style: { left: '42%', bottom: '-12%', width: 380, height: 360 }, color: '#5B8CFF', opacity: 0.45, blur: 90 },
    { style: { left: '34%', top: '18%', width: 440, height: 440 }, color: '#8EC5FF', opacity: 0.6, blur: 90 },
    { style: { left: '6%', top: '36%', width: 520, height: 380 }, color: '#FFFFFF', opacity: 0.92, blur: 80 },
  ],
}

type AuroraProps = {
  variant: AuroraVariant
}

function Aurora({ variant }: AuroraProps) {
  return (
    <div className="aurora" aria-hidden="true">
      {BLOBS[variant].map((blob, index) => (
        <span
          key={index}
          className="aurora-blob"
          style={{
            ...blob.style,
            background: blob.color,
            opacity: blob.opacity,
            filter: 'blur(' + blob.blur + 'px)',
          }}
        />
      ))}
    </div>
  )
}

export default Aurora
