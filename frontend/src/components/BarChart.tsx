import { Chart, CategoryScale, LinearScale, BarElement } from 'chart.js'
import type { ChartData as ChartJsData, ChartOptions } from 'chart.js'
import { Bar } from 'react-chartjs-2'
import type { ChartData } from '../fakeData'
import { INK, SOFT_BAR, TOP_BAR, barTracks, horizontalGradient, valueLabels } from '../chartTheme'
import { money } from '../format'
import { topProductHeadline } from '../insights'

// Tell Chart.js which parts a bar chart needs.
Chart.register(CategoryScale, LinearScale, BarElement)

// Each bar is 12px tall with 12px of space between bars.
const ROW_HEIGHT = 24

// Grey rails behind the bars, and "$42,000" etc. on the right (the best seller in bold).
// Made once, outside the component, so Chart.js gets the same plugins on every render.
const tracks = barTracks('#F3F4F8')
const labels = valueLabels({
  format: (value) => money(value),
  position: 'right-edge',
  size: 13,
  style: ({ index, values }) => ({
    color: INK,
    weight: index === values.indexOf(Math.max(...values)) ? 600 : 400,
  }),
})

type BarChartProps = {
  data: ChartData
  totalRevenue: number // used for "a third of revenue" in the title
  withTitle?: boolean // false when the page shows the title somewhere else (the report layout)
}

// Top products as horizontal bars. The best seller gets the full blue-to-orange gradient.
function BarChart({ data, totalRevenue, withTitle = true }: BarChartProps) {
  const highest = Math.max(...data.values)
  const topIndex = data.values.indexOf(highest)
  const title = topProductHeadline(data, totalRevenue)

  const chartData: ChartJsData<'bar', number[], string> = {
    labels: data.labels,
    datasets: [
      {
        label: 'Revenue',
        data: data.values,
        backgroundColor: (context) =>
          horizontalGradient(context.chart, context.dataIndex === topIndex ? TOP_BAR : SOFT_BAR),
        barThickness: 12,
        borderRadius: 6,
        borderSkipped: 'start', // round the end of each bar only
      },
    ],
  }

  const options: ChartOptions<'bar'> = {
    indexAxis: 'y', // bars go left to right
    responsive: true,
    maintainAspectRatio: false,
    layout: { padding: { right: 76 } }, // room for the values
    scales: {
      // The values are written next to the bars, so no x axis is needed.
      x: { display: false, min: 0, max: highest },
      y: {
        grid: { display: false },
        border: { display: false },
        // crossAlign 'far' lines the product names up on the left.
        ticks: { color: INK, font: { size: 13 }, padding: 12, crossAlign: 'far' },
      },
    },
    plugins: { tooltip: { enabled: false } },
  }

  return (
    <section>
      {withTitle && <h2 className="section-title">{title}</h2>}
      <div className="chart-canvas" style={{ height: data.labels.length * ROW_HEIGHT + 8 }}>
        <Bar
          data={chartData}
          options={options}
          plugins={[tracks, labels]}
          role="img"
          aria-label={
            'Revenue by product: ' +
            data.labels.map((label, i) => label + ' ' + money(data.values[i])).join(', ') +
            '.'
          }
        />
      </div>
    </section>
  )
}

export default BarChart
