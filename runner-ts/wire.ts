// Writes an attempt's JSONL logs, one line per exchange: the bridge's wire lines (docs/04, B2)
// in wire.jsonl, the model's requests (docs/03, Phase 1.5) in model.jsonl.
// Each line is appended as its exchange finishes, so a crash keeps everything up to the crash.
// An attempt has tens of lines, so a synchronous append costs nothing and keeps lines in order.

import { appendFileSync } from 'node:fs'

export function jsonlWriter(file: URL | string): (line: unknown) => void {
  return (line) => appendFileSync(file, JSON.stringify(line) + '\n')
}
