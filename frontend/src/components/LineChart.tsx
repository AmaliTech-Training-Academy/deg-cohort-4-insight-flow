import {
  Chart,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Tooltip,
} from 'chart.js'
import { Line } from 'react-chartjs-2'
import type { ChartData } from '../fakeData'

// Tell Chart.js which parts a line chart needs.
Chart.register(CategoryScale, LinearScale, PointElement, LineElement, Tooltip)

type LineChartProps = {
  title: string
  data: ChartData
}

function LineChart({ title, data }: LineChartProps) {
  const chartData = {
    labels: data.labels,
    datasets: [
      {
        label: title,
        data: data.values,
        borderColor: '#1e3a8a',
        backgroundColor: '#1e3a8a',
      },
    ],
  }

  return (
    <div className="chart-card">
      <h2 className="chart-title">{title}</h2>
      <Line data={chartData} />
    </div>
  )
}

export default LineChart
