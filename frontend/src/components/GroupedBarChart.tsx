import { Chart, CategoryScale, LinearScale, BarElement } from 'chart.js'
import type { ChartData as ChartJsData, ChartOptions } from 'chart.js'
import { Bar } from 'react-chartjs-2'
import type { GroupedChartData } from '../fakeData'
import { GHANA_BAR, INK, MUTED, RWANDA_BAR, horizontalGradient, valueLabels } from '../chartTheme'
import { money, moneyShort } from '../format'
import { regionHeadline } from '../insights'

// Tell Chart.js which parts a bar chart needs.
Chart.register(CategoryScale, LinearScale, BarElement)

// Each region keeps its colour, even when it is the only one shown.
const REGION_STYLES: Record<string, { stops: [number, string][]; swatch: string; text: string }> = {
  Ghana: { stops: GHANA_BAR, swatch: 'swatch-ghana', text: INK },
  Rwanda: { stops: RWANDA_BAR, swatch: 'swatch-rwanda', text: MUTED },
}
const OTHER_REGION = { stops: GHANA_BAR, swatch: 'swatch-ghana', text: INK }

function styleFor(name: string) {
  return REGION_STYLES[name] || OTHER_REGION
}

// Each month gets 50px: two 10px bars, each in a 15px slot so their labels don't touch.
const ROW_HEIGHT = 50

// Writes "$148k" just past the end of each bar, in the region's text colour.
const labels = valueLabels({
  format: (value) => moneyShort(value),
  position: 'after-bar',
  size: 12,
  style: ({ label }) => ({ color: styleFor(label).text, weight: 400 }),
})

type GroupedBarChartProps = {
  data: GroupedChartData
  withTitle?: boolean // false when the page shows the title somewhere else (the report layout)
}

// Monthly revenue per region: one pair of bars per month.
function GroupedBarChart({ data, withTitle = true }: GroupedBarChartProps) {
  const { title, note } = regionHeadline(data)

  // The biggest value fills the full width, so every bar is drawn to the same scale.
  let highest = 0
  for (const series of data.series) {
    highest = Math.max(highest, ...series.values)
  }

  // One dataset per region: Chart.js draws them as a pair for each month.
  const chartData: ChartJsData<'bar', number[], string> = {
    labels: data.labels,
    datasets: data.series.map((series) => ({
      label: series.name,
      data: series.values,
      backgroundColor: (context) => horizontalGradient(context.chart, styleFor(series.name).stops),
      borderRadius: 6,
      borderSkipped: 'start',
      // Together these give 10px bars: 50px row x 0.6 = two 15px slots, x 0.667 = 10px.
      categoryPercentage: data.series.length > 1 ? 0.6 : 0.3,
      barPercentage: 0.667,
    })),
  }

  const options: ChartOptions<'bar'> = {
    indexAxis: 'y',
    responsive: true,
    maintainAspectRatio: false,
    layout: { padding: { right: 56 } }, // room for the value after the longest bar
    scales: {
      x: { display: false, min: 0, max: highest },
      y: {
        grid: { display: false },
        border: { display: false },
        ticks: { color: INK, font: { size: 13 }, padding: 12 },
      },
    },
    plugins: { tooltip: { enabled: false } },
  }

  const description = data.labels
    .map(
      (month, i) =>
        month + ': ' + data.series.map((series) => series.name + ' ' + money(series.values[i])).join(', '),
    )
    .join('; ')

  return (
    <section>
      {withTitle && <h2 className="section-title">{title}</h2>}
      {withTitle && note && <p className="chart-note">{note}</p>}

      <div className="legend" style={{ marginTop: withTitle ? 14 : 0 }}>
        {data.series.map((series) => (
          <span key={series.name} className="legend-item">
            <span className={'legend-swatch ' + styleFor(series.name).swatch} />
            {series.name}
          </span>
        ))}
      </div>

      <div className="chart-canvas" style={{ height: data.labels.length * ROW_HEIGHT, marginTop: 8 }}>
        <Bar
          data={chartData}
          options={options}
          plugins={[labels]}
          role="img"
          aria-label={'Monthly revenue by region. ' + description + '.'}
        />
      </div>
    </section>
  )
}

export default GroupedBarChart
