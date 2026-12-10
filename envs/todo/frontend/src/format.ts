// Dates and times as the page shows them. The world's dates and times are read from their strings
// (YYYY-MM-DD, YYYY-MM-DDTHH:MM:SS), never through the browser's time zone: the world has its own clock.
import type { WorldClock } from './api/client'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

function parts(iso: string) {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  return { y, m, d, weekday: new Date(Date.UTC(y, m - 1, d)).getUTCDay() }
}

// "28 Nov", with the year when it isn't the world's year
export function shortDate(iso: string, today?: string): string {
  const { y, m, d } = parts(iso)
  const year = today && Number(today.slice(0, 4)) !== y ? ` ${y}` : ''
  return `${d} ${MONTHS[m - 1]}${year}`
}

// "Fri 4 Dec 17:00", with the year when it isn't the world's year ("Sat 1 Jan 2028 09:00")
export function dayTime(iso: string, today?: string): string {
  const { y, m, d, weekday } = parts(iso)
  const year = today && Number(today.slice(0, 4)) !== y ? ` ${y}` : ''
  return `${DAYS[weekday]} ${d} ${MONTHS[m - 1]}${year} ${iso.slice(11, 16)}`
}

// "Thursday 3 December 2026 · 10:00"
export function worldTime(clock: WorldClock): string {
  const { y, m, d } = parts(clock.today)
  const day = new Date(Date.UTC(y, m - 1, d)).toLocaleDateString('en-GB', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    timeZone: 'UTC'
  })
  return `${day} · ${clock.now.slice(11, 16)}`
}

// Where a task's due date stands against the world's today.
export function dueState(due: string | null, done: boolean, today: string): 'overdue' | 'today' | null {
  if (!due || done || !today) return null
  if (due < today) return 'overdue'
  if (due === today) return 'today'
  return null
}
