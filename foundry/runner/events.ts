// The attempt's event log: runs/<attempt>/events.jsonl, one JSON object per line, in the order things
// happened. It is the single raw record of an attempt; every other format is built from it.
//
// Every line: { v, seq, t, source, kind, data }. `data` holds the source's own record, so its field
// names never clash with the envelope's (the harness's error event has its own `kind`, wire and
// model lines their own `seq`).
//
// Two processes write the file, never at once: Foundry control (src/foundry/events.py) writes the
// opening lines, the runner appends from the `seq` control gave it in spec.json, and control appends
// the closing lines after the runner has exited. A line is one synchronous append, so a crash keeps
// every finished line. A log is never rewritten: a change adds fields or kinds, and one that breaks
// readers raises `v`. Schema: foundry/schema/events.v1.schema.json.

import { appendFileSync } from 'node:fs'
import type { CompletionEvent } from '../../vendor/qvac-harness/index.ts'

export const EVENTS_VERSION = 1
export const EVENTS_FILE = 'events.jsonl'

export type Source = 'control' | 'runner' | 'harness' | 'model' | 'mcp'

export interface EventLine {
  readonly v: typeof EVENTS_VERSION
  readonly seq: number
  readonly t: string
  readonly source: Source
  readonly kind: string
  readonly data: unknown
}

export interface EventLog {
  // writes one line now; throws when it cannot be written
  append(source: Source, kind: string, data: unknown): void
  // a harness event, with consecutive text or thinking pieces of one round joined into one line
  harness(event: CompletionEvent): void
  // writes the text gathered so far
  flush(): void
  // the seq the next line will get
  readonly next: number
}

interface Gathered {
  readonly type: 'content' | 'thinking'
  readonly key: string
  readonly rest: Record<string, unknown>
  text: string
  pieces: number
  readonly tStart: string
  tEnd: string
}

export function openEventLog(file: URL | string, nextSeq: number, now: () => Date = () => new Date()): EventLog {
  let seq = nextSeq
  let gathered: Gathered | null = null

  function append(source: Source, kind: string, data: unknown): void {
    const line: EventLine = { v: EVENTS_VERSION, seq, t: now().toISOString(), source, kind, data }
    appendFileSync(file, JSON.stringify(line) + '\n')
    seq++
  }

  function flush(): void {
    if (!gathered) return
    const { type, rest, text, pieces, tStart, tEnd } = gathered
    gathered = null
    append('harness', type, { ...rest, text, pieces, tStart, tEnd })
  }

  return {
    append(source, kind, data) {
      flush()
      append(source, kind, data)
    },

    harness(event) {
      const { type, ...rest } = event as CompletionEvent & Record<string, unknown>
      if (type === 'content' || type === 'thinking') {
        const { text, ...where } = rest as { text: string } & Record<string, unknown>
        // pieces join only within one run, round and agent
        const key = JSON.stringify([type, where.runId, where.round, where.agent])
        const t = now().toISOString()
        if (gathered?.key !== key) {
          flush()
          gathered = { type, key, rest: where, text: '', pieces: 0, tStart: t, tEnd: t }
        }
        gathered.text += text
        gathered.pieces++
        gathered.tEnd = t
        return
      }

      flush()
      append('harness', type, rest)
    },

    flush,

    get next() {
      return seq
    }
  }
}
