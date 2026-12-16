import {
  Chart,
  CategoryScale,
  LinearScale,
  BarElement,
  Tooltip,
} from 'chart.js'
import { Bar } from 'react-chartjs-2'
import type { ChartData } from '../fakeData'

// Tell Chart.js which parts a bar chart needs.
Chart.register(CategoryScale, LinearScale, BarElement, Tooltip)

type BarChartProps = {
  title: string
  data: ChartData
}

function BarChart({ title, data }: BarChartProps) {
  const chartData = {
    labels: data.labels,
    datasets: [
      {
        label: title,
        data: data.values,
        backgroundColor: '#3b82f6',
      },
    ],
  }

  return (
    <div className="chart-card">
      <h2 className="chart-title">{title}</h2>
      <Bar data={chartData} />
    </div>
  )
}

export default BarChart
