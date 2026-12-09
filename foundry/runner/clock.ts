// One clock per attempt. An env's world has a fixed "today" (SIMS_TODAY); the harness stamps the user
// turn with its clock ("[Current local time: ...]"). Left on the machine's clock, the model sees two
// dates and the verdict depends on the day the test runs (notes04 §7). So the runner asks the env
// for its date and hands the harness a clock frozen at that date (its `now` option).

const TIMEOUT_MS = 10_000
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/

// the time of day every attempt is stamped with
export const STAMP_TIME = '10:00:00'

export interface FrozenClock {
  // the world's date, YYYY-MM-DD
  readonly today: string
  // the one instant every round is stamped with, in ms
  readonly at: number
  readonly now: () => number
}

// The date the env's tools report (`GET /meta/today` on its API), so the stamp and the tools agree.
export async function worldToday(apiUrl: string, timeoutMs = TIMEOUT_MS): Promise<string> {
  const url = `${apiUrl}/meta/today`
  let response: Response
  try {
    response = await fetch(url, { signal: AbortSignal.timeout(timeoutMs) })
  } catch (err) {
    throw new Error(`${url}: ${err instanceof Error ? err.message : String(err)}`)
  }

  if (!response.ok) {
    throw new Error(`${url}: HTTP ${response.status}`)
  }

  const today = ((await response.json().catch(() => null)) as { today?: unknown } | null)?.today
  if (typeof today !== 'string' || !ISO_DATE.test(today) || Number.isNaN(Date.parse(today))) {
    throw new Error(`${url}: expected {"today": "YYYY-MM-DD"}, got ${JSON.stringify(today)}`)
  }

  return today
}

// Local time, so the stamp reads that date and hour on any machine; only its UTC offset varies.
export function frozenClock(today: string, time = STAMP_TIME): FrozenClock {
  const at = new Date(`${today}T${time}`).getTime()
  if (!ISO_DATE.test(today) || Number.isNaN(at)) {
    throw new Error(`not a date and time: ${today}T${time}`)
  }

  return { today, at, now: () => at }
}

// The instant as the harness shows it: local wall time with its UTC offset, e.g. 2026-12-03T10:00:00+04:00.
export function localIso(at: number): string {
  const date = new Date(at)
  const p = (n: number) => String(n).padStart(2, '0')
  const offset = -date.getTimezoneOffset()
  const abs = Math.abs(offset)
  return (
    `${date.getFullYear()}-${p(date.getMonth() + 1)}-${p(date.getDate())}T` +
    `${p(date.getHours())}:${p(date.getMinutes())}:${p(date.getSeconds())}` +
    `${offset < 0 ? '-' : '+'}${p(Math.floor(abs / 60))}:${p(abs % 60)}`
  )
}
