// One clock per attempt. Each world has its own date and time (its sims_world row, which the env's
// API reports at GET /meta/today); the harness stamps the user turn with its clock ("[Current local
// time: ...]"). Left on the machine's clock, the model sees two dates and the verdict depends on the
// day the test runs (notes04 §7). So control reads the world's clock after the reset and puts it in
// the spec (`today`, `time`), and the runner hands the harness a clock frozen at that instant (its
// `now` option).

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/

export interface FrozenClock {
  // the world's date, YYYY-MM-DD
  readonly today: string
  // the one instant every round is stamped with, in ms
  readonly at: number
  readonly now: () => number
}

// Local time, so the stamp reads that date and hour on any machine; only its UTC offset varies.
export function frozenClock(today: string, time: string): FrozenClock {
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
