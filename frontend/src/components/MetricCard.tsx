type MetricCardProps = {
  title: string
  value: string
}

function MetricCard({ title, value }: MetricCardProps) {
  return (
    <div className="metric-card">
      <p className="metric-title">{title}</p>
      <p className="metric-value">{value}</p>
    </div>
  )
}

export default MetricCard
