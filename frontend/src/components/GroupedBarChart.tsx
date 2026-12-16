import {
  Chart,
  CategoryScale,
  LinearScale,
  BarElement,
  Tooltip,
  Legend,
} from 'chart.js'
import { Bar } from 'react-chartjs-2'
import type { GroupedChartData } from '../fakeData'

// Legend shows which colour is which series (e.g. Ghana / Rwanda).
Chart.register(CategoryScale, LinearScale, BarElement, Tooltip, Legend)

const COLORS = ['#1e3a8a', '#f59e0b', '#10b981', '#ef4444']

type GroupedBarChartProps = {
  title: string
  data: GroupedChartData
}

function GroupedBarChart({ title, data }: GroupedBarChartProps) {
  // One dataset per series: Chart.js draws them side by side for each label.
  const datasets = []
  for (let i = 0; i < data.series.length; i++) {
    datasets.push({
      label: data.series[i].name,
      data: data.series[i].values,
      backgroundColor: COLORS[i % COLORS.length],
    })
  }

  return (
    <div className="chart-card">
      <h2 className="chart-title">{title}</h2>
      <Bar data={{ labels: data.labels, datasets: datasets }} />
    </div>
  )
}

export default GroupedBarChart
