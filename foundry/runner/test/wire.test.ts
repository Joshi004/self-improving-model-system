import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import type { WireLine } from '../bridge.ts'
import { jsonlWriter } from '../wire.ts'

test('jsonlWriter appends one parseable line per exchange', () => {
  const dir = mkdtempSync(join(tmpdir(), 'sims-wire-'))
  try {
    const file = join(dir, 'wire.jsonl')
    const write = jsonlWriter(file)
    write({ seq: 1, method: 'initialize', response: { body: 'a\nb' } } as unknown as WireLine)
    write({ seq: 2, method: 'tools/list' } as unknown as WireLine)
    const lines = readFileSync(file, 'utf8').split('\n')
    assert.equal(lines.pop(), '')
    assert.deepEqual(lines.map((line) => JSON.parse(line).seq), [1, 2])
    assert.equal(JSON.parse(lines[0]).response.body, 'a\nb')
  } finally {
    rmSync(dir, { recursive: true })
  }
})
