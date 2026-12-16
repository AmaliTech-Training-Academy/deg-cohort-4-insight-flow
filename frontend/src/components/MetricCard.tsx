type MetricCardProps = {
  title: string
  value: string
  unit?: string // optional smaller text after the value, e.g. "/ 5"
  note?: string // optional small line under the value, e.g. a trend
  trend?: 'up' | 'down' // colours the note: blue when up, orange when down
}

// One figure in the row under the summary sentence.
function MetricCard({ title, value, unit, note, trend }: MetricCardProps) {
  return (
    <div className="figure">
      <p className="figure-label">{title}</p>
      <p className="figure-value">
        {value}
        {unit && <span className="figure-unit"> {unit}</span>}
      </p>
      {note && <p className={trend ? 'figure-note ' + trend : 'figure-note'}>{note}</p>}
    </div>
  )
}

export default MetricCard
