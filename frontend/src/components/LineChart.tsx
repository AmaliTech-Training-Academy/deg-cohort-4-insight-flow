import {
  Chart,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Tooltip,
} from 'chart.js'
import type { ChartData as ChartJsData, ChartOptions } from 'chart.js'
import { Line } from 'react-chartjs-2'
import type { ChartData } from '../fakeData'
import { AVERAGE_LINE, AXIS, GRID, horizontalGradient, tintedArea, tooltipStyle } from '../chartTheme'
import { formatDay, formatDayWithYear, formatRange, money, moneyShort } from '../format'
import { dailyRevenueHeadline, sevenDayAverage } from '../insights'

// Tell Chart.js which parts a line chart needs.
Chart.register(CategoryScale, LinearScale, PointElement, LineElement, Tooltip)

// Made once, outside the component, so Chart.js gets the same plugin on every render.
// Dataset 0 is the 7-day average (see below), so the tint goes under that line.
const tint = tintedArea(0)

const options: ChartOptions<'line'> = {
  responsive: true,
  maintainAspectRatio: false,
  // Hovering anywhere above a day shows that day's numbers.
  interaction: { mode: 'index', intersect: false },
  layout: { padding: { top: 8 } },
  scales: {
    x: {
      grid: { display: false },
      border: { color: AXIS },
      ticks: {
        maxRotation: 0,
        autoSkipPadding: 32,
        // Labels are "YYYY-MM-DD"; show them as "16 Sep".
        callback: function (value) {
          return formatDay(this.getLabelForValue(Number(value)))
        },
      },
    },
    y: {
      grid: { color: GRID },
      border: { display: false },
      ticks: {
        maxTicksLimit: 4,
        padding: 8,
        callback: (value) => moneyShort(Number(value)),
      },
    },
  },
  plugins: {
    tooltip: {
      ...tooltipStyle,
      // The first days of data have no average yet: leave that line out.
      filter: (item) => item.parsed.y !== null,
      callbacks: {
        title: (items) => formatDayWithYear(items[0].label),
        label: (item) => item.dataset.label + ': ' + money(Math.round(item.parsed.y ?? 0)),
      },
    },
  },
}

type LineChartProps = {
  data: ChartData // the days inside the chosen date range
  allDays: ChartData // every day we have, used for the 7-day average
  withTitle?: boolean // false when the page shows the title somewhere else (the report layout)
}

// Daily revenue (thin grey line) with its 7-day average (thick gradient line) on top.
function LineChart({ data, allDays, withTitle = true }: LineChartProps) {
  const average = sevenDayAverage(allDays, data.labels)
  const title = dailyRevenueHeadline(data, average)

  // Chart.js draws the first dataset on top, so the average comes first.
  const chartData: ChartJsData<'line', (number | null)[], string> = {
    labels: data.labels,
    datasets: [
      {
        label: '7-day average',
        data: average,
        borderColor: (context) => horizontalGradient(context.chart, AVERAGE_LINE),
        borderWidth: 4,
        borderCapStyle: 'round',
        borderJoinStyle: 'round',
        tension: 0.35,
        pointRadius: 0,
        pointHoverRadius: 5,
        pointHoverBackgroundColor: '#FFFFFF',
        pointHoverBorderColor: '#1F4FA8',
        pointHoverBorderWidth: 2,
      },
      {
        label: 'Revenue',
        data: data.values,
        borderColor: '#B8C1CC',
        borderWidth: 1.5,
        pointRadius: 0,
        pointHoverRadius: 3,
        pointHoverBackgroundColor: '#8A94A3',
        pointHoverBorderWidth: 0,
      },
    ],
  }

  const range =
    data.labels.length > 0
      ? formatRange(data.labels[0], data.labels[data.labels.length - 1])
      : 'the chosen dates'

  const legend = (
    <div className="legend">
      <span className="legend-item">
        <span className="legend-swatch swatch-average" />
        7-day average
      </span>
      <span className="legend-item">
        <span className="legend-swatch swatch-daily" />
        Each day
      </span>
    </div>
  )

  const chart = (
    <div className="chart-canvas line">
      <Line
        data={chartData}
        options={options}
        plugins={[tint]}
        role="img"
        aria-label={'Daily revenue from ' + range + ', with a 7-day average. ' + title + '.'}
      />
    </div>
  )

  // Without a title: just the colour key and the chart.
  if (!withTitle) {
    return (
      <div>
        {legend}
        {chart}
      </div>
    )
  }

  return (
    <section className="chart-section">
      <div className="chart-header">
        <h2 className="section-title">{title}</h2>
        {legend}
      </div>
      {chart}
    </section>
  )
}

export default LineChart
