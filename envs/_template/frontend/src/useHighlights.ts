import { useEffect, useRef, useState } from 'react'

const HIGHLIGHT_MS = 2000

// Ids of rows that appeared or changed in the last 2 s (compared by `version`, e.g. updated_at).
// The first load highlights nothing.
export function useHighlights<T>(
  rows: readonly T[] | undefined,
  id: (row: T) => number,
  version: (row: T) => string
): ReadonlySet<number> {
  const seen = useRef<Map<number, string> | null>(null)
  const [lit, setLit] = useState<ReadonlyMap<number, number>>(new Map())

  useEffect(() => {
    if (!rows) return
    const previous = seen.current
    const current = new Map(rows.map((row) => [id(row), version(row)]))
    seen.current = current
    if (!previous) return
    const changed = [...current].filter(([key, v]) => previous.get(key) !== v).map(([key]) => key)
    if (!changed.length) return
    const until = Date.now() + HIGHLIGHT_MS
    setLit((old) => new Map([...old, ...changed.map((key) => [key, until] as const)]))
  }, [rows, id, version])

  useEffect(() => {
    if (!lit.size) return
    const timer = setTimeout(() => {
      const now = Date.now()
      setLit((old) => new Map([...old].filter(([, until]) => until > now)))
    }, 250)
    return () => clearTimeout(timer)
  }, [lit])

  return new Set(lit.keys())
}
