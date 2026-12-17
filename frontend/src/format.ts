// Small helpers that turn numbers and dates into the text we show on screen.

// Our own month names, so every browser writes "Sep" (some write "Sept").
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

// 125400 -> "$125,400". Pass 2 for cents: 234.83 -> "$234.83".
export function money(value: number, decimals = 0): string {
  return (
    '$' +
    value.toLocaleString('en-US', {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    })
  )
}

// Short form for chart axes and bar labels: 148000 -> "$148k", 1250000 -> "$1.3M".
export function moneyShort(value: number): string {
  if (Math.abs(value) >= 1_000_000) {
    return '$' + (value / 1_000_000).toFixed(1) + 'M'
  }
  if (Math.abs(value) >= 1000) {
    return '$' + Math.round(value / 1000) + 'k'
  }
  return '$' + value
}

// --- Calendar days, written as "YYYY-MM-DD" (the format the filters use) ---

// Read the text as a UTC date, so the day never shifts with the user's time zone.
function parseDay(day: string): Date {
  return new Date(day + 'T00:00:00Z')
}

// "2026-09-16" -> "16 Sep"
export function formatDay(day: string): string {
  const date = parseDay(day)
  return date.getUTCDate() + ' ' + MONTHS[date.getUTCMonth()]
}

// "2026-09-16" -> "16 Sep 2026"
export function formatDayWithYear(day: string): string {
  return formatDay(day) + ' ' + parseDay(day).getUTCFullYear()
}

// Two days -> "16 Sep to 14 Dec 2026". The year is written once when both days share it.
export function formatRange(start: string, end: string): string {
  if (start === end) {
    return formatDayWithYear(start)
  }
  if (start.slice(0, 4) === end.slice(0, 4)) {
    return formatDay(start) + ' to ' + formatDayWithYear(end)
  }
  return formatDayWithYear(start) + ' to ' + formatDayWithYear(end)
}

// Move a day forwards or backwards: addDays("2026-12-14", -6) -> "2026-12-08".
export function addDays(day: string, days: number): string {
  const date = parseDay(day)
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

// --- Times from the backend (ISO timestamps), shown in the user's own time zone ---

function twoDigits(value: number): string {
  return String(value).padStart(2, '0')
}

// "2026-12-16T10:47:00Z" -> "10:47" (in local time)
export function formatTime(timestamp: string): string {
  const date = new Date(timestamp)
  return twoDigits(date.getHours()) + ':' + twoDigits(date.getMinutes())
}

// "2026-12-16T10:45:00Z" -> "16 Dec, 10:45". Pass " at " to get "16 Dec at 10:45".
export function formatDayTime(timestamp: string, joiner = ', '): string {
  const date = new Date(timestamp)
  return date.getDate() + ' ' + MONTHS[date.getMonth()] + joiner + formatTime(timestamp)
}

// True when both timestamps fall on the same local day.
export function isSameDay(first: string, second: string): boolean {
  return new Date(first).toDateString() === new Date(second).toDateString()
}
