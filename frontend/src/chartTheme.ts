// Shared look for every Chart.js chart: fonts, colours, gradients and two small
// drawing plugins (value labels and the soft tint under the revenue line).

import { Chart } from 'chart.js'
import type { Chart as ChartInstance, Plugin, PointElement } from 'chart.js'

export const INK = '#1B2230'
export const MUTED = '#586272'
export const GRID = '#EEF1F4'
export const AXIS = '#C9D0D9'

const FONT = "'IBM Plex Sans', system-ui, sans-serif"

Chart.defaults.font.family = FONT
Chart.defaults.font.size = 12
Chart.defaults.color = MUTED

// People who ask their system for less motion get charts without the grow-in animation.
if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
  Chart.defaults.animation = false
}

// Dark tooltip that matches the page text colour.
export const tooltipStyle = {
  backgroundColor: INK,
  titleColor: '#FFFFFF',
  bodyColor: '#FFFFFF',
  padding: 10,
  cornerRadius: 8,
  displayColors: false,
  titleFont: { family: FONT, size: 12, weight: 600 },
  bodyFont: { family: FONT, size: 13 },
}

// --- Gradients ---------------------------------------------------------------
// Each list is [position from 0 (left) to 1 (right), colour].

type GradientStops = [number, string][]

// The 7-day average line: blue on the left warming to orange on the right.
export const AVERAGE_LINE: GradientStops = [
  [0, '#2F6BFF'],
  [0.45, '#7FA8FF'],
  [0.62, '#FFAE88'],
  [1, '#FF7A45'],
]

// The best-selling product's bar.
export const TOP_BAR: GradientStops = [
  [0, '#2F6BFF'],
  [0.55, '#4F7FFF'],
  [0.85, '#FF8A5B'],
  [1, '#FFC8A8'],
]

// The other products' bars: the same idea, much lighter.
export const SOFT_BAR: GradientStops = [
  [0, '#BFD3FF'],
  [0.6, '#CDDCFF'],
  [1, '#FFD3BE'],
]

export const GHANA_BAR: GradientStops = [
  [0, '#2F6BFF'],
  [0.6, '#4A7FFF'],
  [1, '#8EC5FF'],
]

export const RWANDA_BAR: GradientStops = [
  [0, '#FF8A5B'],
  [0.6, '#F08360'],
  [1, '#D97757'],
]

// A left-to-right gradient across the chart's drawing area.
// On the very first draw the area isn't measured yet, so we return the first colour.
export function horizontalGradient(chart: ChartInstance, stops: GradientStops): CanvasGradient | string {
  const area = chart.chartArea
  if (!area) {
    return stops[0][1]
  }
  const gradient = chart.ctx.createLinearGradient(area.left, 0, area.right, 0)
  for (const [offset, color] of stops) {
    gradient.addColorStop(offset, color)
  }
  return gradient
}

// --- Plugins -----------------------------------------------------------------

type LabelStyle = { color: string; weight: number }

// What the style function gets to look at for each bar.
type BarInfo = {
  label: string // the dataset's name, e.g. "Ghana"
  index: number // which bar in the dataset
  values: number[] // every value in the dataset
}

type ValueLabelOptions = {
  format: (value: number) => string
  // 'after-bar': just past the end of each bar. 'right-edge': lined up on the right.
  position: 'after-bar' | 'right-edge'
  size: number
  style: (bar: BarInfo) => LabelStyle
}

// Writes each bar's value next to it (horizontal bar charts only).
// Chart.js keeps a plugin from the chart's first render, so the plugin reads everything
// it needs from the chart's current data rather than from the component's props.
export function valueLabels(options: ValueLabelOptions): Plugin<'bar'> {
  return {
    id: 'valueLabels',
    afterDatasetsDraw(chart) {
      const { ctx } = chart
      ctx.save()
      ctx.textBaseline = 'middle'
      ctx.textAlign = options.position === 'right-edge' ? 'right' : 'left'

      chart.data.datasets.forEach((dataset, datasetIndex) => {
        const meta = chart.getDatasetMeta(datasetIndex)
        if (meta.hidden) {
          return
        }
        const values = dataset.data.filter((value): value is number => typeof value === 'number')
        meta.data.forEach((bar, index) => {
          const value = dataset.data[index]
          if (typeof value !== 'number') {
            return
          }
          const style = options.style({ label: dataset.label ?? '', index, values })
          ctx.fillStyle = style.color
          ctx.font = style.weight + ' ' + options.size + 'px ' + FONT
          const x = options.position === 'right-edge' ? chart.width - 2 : bar.x + 8
          ctx.fillText(options.format(value), x, bar.y)
        })
      })
      ctx.restore()
    },
  }
}

// Light grey rails behind each bar, so short bars still read against the full width.
export function barTracks(color: string): Plugin<'bar'> {
  return {
    id: 'barTracks',
    beforeDatasetsDraw(chart) {
      const { ctx, chartArea } = chart
      ctx.save()
      ctx.fillStyle = color
      for (const bar of chart.getDatasetMeta(0).data) {
        const { height } = bar.getProps(['height'], true) as { height: number }
        ctx.beginPath()
        ctx.roundRect(chartArea.left, bar.y - height / 2, chartArea.right - chartArea.left, height, height / 2)
        ctx.fill()
      }
      ctx.restore()
    },
  }
}

// Soft blue, orange and sky glows under one line, the same colours as the page header.
const GLOWS = [
  { x: 0.2, y: 0.6, radius: 0.5, color: '47, 107, 255', alpha: 0.16 },
  { x: 0.65, y: 0.75, radius: 0.45, color: '255, 138, 91', alpha: 0.2 },
  { x: 0.9, y: 0.4, radius: 0.35, color: '142, 197, 255', alpha: 0.3 },
]

export function tintedArea(datasetIndex: number): Plugin<'line'> {
  return {
    id: 'tintedArea',
    beforeDatasetsDraw(chart) {
      const { ctx, chartArea } = chart
      const points = chart
        .getDatasetMeta(datasetIndex)
        .data.filter((point) => !(point as PointElement).skip)
      if (points.length < 2) {
        return
      }

      // Only paint inside the shape between the line and the bottom of the chart.
      ctx.save()
      ctx.beginPath()
      ctx.moveTo(points[0].x, chartArea.bottom)
      for (const point of points) {
        ctx.lineTo(point.x, point.y)
      }
      ctx.lineTo(points[points.length - 1].x, chartArea.bottom)
      ctx.closePath()
      ctx.clip()

      const width = chartArea.right - chartArea.left
      const height = chartArea.bottom - chartArea.top
      for (const glow of GLOWS) {
        const x = chartArea.left + glow.x * width
        const y = chartArea.top + glow.y * height
        const gradient = ctx.createRadialGradient(x, y, 0, x, y, glow.radius * width)
        gradient.addColorStop(0, 'rgba(' + glow.color + ', ' + glow.alpha + ')')
        gradient.addColorStop(1, 'rgba(' + glow.color + ', 0)')
        ctx.fillStyle = gradient
        ctx.fillRect(chartArea.left, chartArea.top, width, height)
      }
      ctx.restore()
    },
  }
}
