import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import type { CompletionEvent } from '../../../vendor/qvac-harness/index.ts'
import { openEventLog, type EventLine } from '../events.ts'

function withLog(run: (file: string, read: () => EventLine[]) => void): void {
  const dir = mkdtempSync(join(tmpdir(), 'sims-events-'))
  try {
    const file = join(dir, 'events.jsonl')
    run(file, () =>
      readFileSync(file, 'utf8')
        .split('\n')
        .filter(Boolean)
        .map((line) => JSON.parse(line))
    )
  } finally {
    rmSync(dir, { recursive: true })
  }
}

const text = (type: 'content' | 'thinking', t: string, round = 1) => ({ type, text: t, round }) as CompletionEvent

test('lines carry the envelope, with seq starting where control left off and rising by one', () => {
  withLog((file, read) => {
    const log = openEventLog(file, 7, () => new Date('2026-12-09T10:00:00.000Z'))
    log.append('runner', 'start', { node: 'v24' })
    log.append('mcp', 'exchange', { seq: 1, kind: 'not the envelope' })
    assert.equal(log.next, 9)
    assert.deepEqual(read(), [
      { v: 1, seq: 7, t: '2026-12-09T10:00:00.000Z', source: 'runner', kind: 'start', data: { node: 'v24' } },
      { v: 1, seq: 8, t: '2026-12-09T10:00:00.000Z', source: 'mcp', kind: 'exchange', data: { seq: 1, kind: 'not the envelope' } }
    ])
  })
})

test('a harness event keeps its fields under data, without its type', () => {
  withLog((file, read) => {
    const log = openEventLog(file, 1)
    log.harness({ type: 'tool-call', name: 'todo__list_tasks', args: { list: 'Home' }, round: 1, callId: 'c1' } as CompletionEvent)
    log.harness({ type: 'error', message: 'boom', kind: 'machine' } as CompletionEvent)
    const [call, error] = read()
    assert.equal(call.source, 'harness')
    assert.equal(call.kind, 'tool-call')
    assert.deepEqual(call.data, { name: 'todo__list_tasks', args: { list: 'Home' }, round: 1, callId: 'c1' })
    assert.equal(error.kind, 'error')
    assert.deepEqual(error.data, { message: 'boom', kind: 'machine' })
  })
})

test('consecutive text pieces of one type and round become one line', () => {
  withLog((file, read) => {
    const log = openEventLog(file, 1)
    log.harness(text('thinking', 'Let me '))
    log.harness(text('thinking', 'look.'))
    log.harness(text('content', 'Done'))
    log.harness(text('content', '.'))
    log.harness(text('content', 'Next', 2))
    log.flush()
    const lines = read()
    assert.deepEqual(
      lines.map((line) => [line.kind, (line.data as { text: string }).text, (line.data as { pieces: number }).pieces]),
      [
        ['thinking', 'Let me look.', 2],
        ['content', 'Done.', 2],
        ['content', 'Next', 1]
      ]
    )
    assert.deepEqual(
      lines.map((line) => line.seq),
      [1, 2, 3]
    )
    const data = lines[0].data as Record<string, unknown>
    assert.equal(data.round, 1)
    assert.equal(typeof data.tStart, 'string')
    assert.equal(typeof data.tEnd, 'string')
  })
})

test('any other line writes the gathered text first, so the order stays true', () => {
  withLog((file, read) => {
    const log = openEventLog(file, 1)
    log.harness(text('content', 'thrown '))
    log.harness(text('content', 'away'))
    log.harness({ type: 'round-reset', runId: 'r', round: 1, replacedTypes: ['content'] } as CompletionEvent)
    log.harness(text('content', 'kept'))
    log.append('model', 'request', { round: 1 })
    log.flush()
    assert.deepEqual(
      read().map((line) => [line.source, line.kind]),
      [
        ['harness', 'content'],
        ['harness', 'round-reset'],
        ['harness', 'content'],
        ['model', 'request']
      ]
    )
  })
})

test('a line that cannot be written throws, and takes no seq', () => {
  const log = openEventLog(join(tmpdir(), 'sims-no-such-dir', 'events.jsonl'), 3)
  assert.throws(() => log.append('runner', 'start', {}), /ENOENT/)
  assert.equal(log.next, 3)
})
