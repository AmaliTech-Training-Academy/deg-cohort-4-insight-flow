import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { CalendarIcon, ChevronDownIcon } from './Icons'
import { addDays, formatRange } from '../format'

const REGIONS = [
  { value: 'All', label: 'All regions' },
  { value: 'Ghana', label: 'Ghana' },
  { value: 'Rwanda', label: 'Rwanda' },
]

// Shortcut buttons: the last 7, 30 or 90 days of data.
const QUICK_RANGES = [7, 30, 90]

type FiltersProps = {
  startDate: string
  endDate: string
  region: string
  firstDay: string // earliest day we have data for
  lastDay: string // latest day we have data for
  onStartDateChange: (value: string) => void
  onEndDateChange: (value: string) => void
  onRegionChange: (value: string) => void
  children?: ReactNode // extra buttons shown after 7d / 30d / 90d, e.g. Print
}

// Region buttons on the left; the date range pill and 7d / 30d / 90d on the right.
function Filters({
  startDate,
  endDate,
  region,
  firstDay,
  lastDay,
  onStartDateChange,
  onEndDateChange,
  onRegionChange,
  children,
}: FiltersProps) {
  // Whether the From / To box under the date pill is open.
  const [open, setOpen] = useState(false)
  const controlsRef = useRef<HTMLDivElement>(null)
  const pillRef = useRef<HTMLButtonElement>(null)
  const fromRef = useRef<HTMLInputElement>(null)

  // While the box is open: put the cursor in "From", and close the box when the
  // user clicks somewhere else or presses Escape.
  useEffect(() => {
    if (!open) {
      return
    }
    fromRef.current?.focus()

    function handleClick(event: MouseEvent) {
      if (controlsRef.current && !controlsRef.current.contains(event.target as Node)) {
        setOpen(false)
      }
    }
    function handleKey(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        setOpen(false)
        pillRef.current?.focus()
      }
    }

    document.addEventListener('mousedown', handleClick)
    document.addEventListener('keydown', handleKey)
    return () => {
      document.removeEventListener('mousedown', handleClick)
      document.removeEventListener('keydown', handleKey)
    }
  }, [open])

  // First day of "the last N days", never earlier than the data we have.
  function quickRangeStart(days: number): string {
    const start = addDays(lastDay, -(days - 1))
    return start < firstDay ? firstDay : start
  }

  function pickQuickRange(days: number) {
    onStartDateChange(quickRangeStart(days))
    onEndDateChange(lastDay)
    setOpen(false)
  }

  return (
    <div className="filters">
      <div className="region-tabs" role="group" aria-label="Region">
        {REGIONS.map((option) => (
          <button
            key={option.value}
            type="button"
            className="region-tab"
            aria-pressed={region === option.value}
            onClick={() => onRegionChange(option.value)}
          >
            {option.label}
          </button>
        ))}
      </div>

      <div className="date-controls" ref={controlsRef}>
        <button
          ref={pillRef}
          type="button"
          className="date-pill"
          aria-expanded={open}
          aria-controls="date-range-box"
          onClick={() => setOpen(!open)}
        >
          <CalendarIcon />
          <span className="visually-hidden">Dates: </span>
          {formatRange(startDate, endDate)}
          <ChevronDownIcon />
        </button>

        {open && (
          <div id="date-range-box" className="date-popover" role="group" aria-label="Choose dates">
            <label className="field-label">
              From
              <input
                ref={fromRef}
                className="input"
                type="date"
                value={startDate}
                min={firstDay}
                max={endDate}
                onChange={(event) => {
                  // An emptied field would break the filter, so ignore it.
                  if (event.target.value !== '') {
                    onStartDateChange(event.target.value)
                  }
                }}
              />
            </label>
            <label className="field-label">
              To
              <input
                className="input"
                type="date"
                value={endDate}
                min={startDate}
                max={lastDay}
                onChange={(event) => {
                  if (event.target.value !== '') {
                    onEndDateChange(event.target.value)
                  }
                }}
              />
            </label>
            <button
              type="button"
              className="btn btn-small pill-secondary"
              onClick={() => {
                setOpen(false)
                pillRef.current?.focus()
              }}
            >
              Done
            </button>
          </div>
        )}

        <div className="quick-ranges" role="group" aria-label="Quick date range">
          {QUICK_RANGES.map((days) => (
            <button
              key={days}
              type="button"
              className="quick-range"
              aria-label={'Last ' + days + ' days'}
              aria-pressed={endDate === lastDay && startDate === quickRangeStart(days)}
              onClick={() => pickQuickRange(days)}
            >
              {days}d
            </button>
          ))}
        </div>

        {children}
      </div>
    </div>
  )
}

export default Filters
