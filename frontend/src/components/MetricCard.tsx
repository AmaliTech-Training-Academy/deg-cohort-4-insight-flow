type MetricCardProps = {
  title: string
  value: string
  note?: string // optional small line under the value, e.g. a trend
}

function MetricCard({ title, value, note }: MetricCardProps) {
  return (
    <div className="metric-card">
      <p className="metric-title">{title}</p>
      <p className="metric-value">{value}</p>
      {note && <p className="metric-note">{note}</p>}
    </div>
  )
}

export default MetricCard
