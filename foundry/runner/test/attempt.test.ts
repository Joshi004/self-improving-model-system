// One attempt end to end through the harness: the fake MCP server stands in for the env, the fake
// OpenAI server for Bitdeer. Checks what the event log holds, and that the model requests rebuilt
// from it are exactly the ones the model server received.

import assert from 'node:assert/strict'
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { runAttempt } from '../attempt.ts'
import type { EventLine } from '../events.ts'
import { parseSpec } from '../spec.ts'
import { startFake } from './fake-mcp.ts'
import { answer, startFakeOpenai } from './fake-openai.ts'

const KEY = 'test-key-never-logged'

function specFor(mcpUrl: string) {
  return parseSpec({
    v: 2,
    attemptId: '2026-12-09T14-02-11Z_todo-001_a3f9c1',
    task: { id: 'todo/001', env: 'todo', hash: 'sha256:abc' },
    prompt: 'Mark task 1 as done.',
    today: '2026-12-03',
    model: {
      name: 'test',
      source: 'config',
      entry: {
        type: 'remote',
        id: 'vendor/test-model',
        student: 'Qwen3.5-2B-Q4_K_M',
        ctxSize: 8192,
        thinkingRoom: 1000,
        budget: { requests: 10, tokens: 100000 }
      }
    },
    mcp: { name: 'todo', url: mcpUrl },
    tools: ['todo__complete_task', 'todo__list_tasks'],
    run: { defer: false, maxToolRounds: 10 },
    log: { nextSeq: 4 }
  })
}

test('an attempt records every source in one log, and the model requests can be rebuilt from it', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'sims-attempt-'))
  const mcp = await startFake()
  const model = await startFakeOpenai([
    answer({ thinking: 'Task 1 it is.', calls: [{ id: 'c1', name: 'todo__complete_task', args: ['{"task_id": ', '1}'] }] }),
    answer({ content: ['Task 1 ', 'is done.'] })
  ])
  try {
    const logFile = join(dir, 'events.jsonl')
    // control's opening lines, as src/foundry/events.py writes them
    writeFileSync(
      logFile,
      [0, 1, 2, 3].map((seq) => JSON.stringify({ v: 1, seq, t: new Date().toISOString(), source: 'control', kind: 'x', data: {} })).join('\n') + '\n'
    )

    const report = await runAttempt(specFor(mcp.url), {
      logFile,
      endpoint: () => ({ baseUrl: model.url, apiKey: KEY })
    })
    assert.deepEqual(report.infraReasons, [])
    assert.equal(report.toolCalls, 1)

    const text = readFileSync(logFile, 'utf8')
    const lines: EventLine[] = text
      .split('\n')
      .filter(Boolean)
      .map((line) => JSON.parse(line))
    const runner = lines.slice(4)

    // one counter, no gaps, from where control left off
    assert.deepEqual(
      lines.map((line) => line.seq),
      lines.map((_, i) => i)
    )
    assert.ok(runner.every((line) => line.v === 1 && typeof line.t === 'string' && 'data' in line))

    const kinds = runner.map((line) => `${line.source}/${line.kind}`)
    assert.equal(kinds[0], 'runner/start')
    assert.equal(kinds.at(-1), 'runner/report', 'the report is the last line')
    for (const kind of [
      'runner/tools',
      'runner/approval',
      'harness/inference-call',
      'harness/tool-call',
      'harness/tool-result',
      'harness/thinking',
      'harness/content',
      'model/request',
      'mcp/exchange'
    ]) {
      assert.ok(kinds.includes(kind), `the log has a ${kind} line`)
    }
    assert.ok(kinds.indexOf('runner/tools') < kinds.indexOf('harness/inference-call'), 'the tools before the first request')

    const approval = runner.find((line) => line.kind === 'approval')!.data as Record<string, any>
    assert.equal(approval.call.name, 'todo__complete_task')
    assert.deepEqual(approval.call.arguments, { task_id: 1 })
    assert.deepEqual([approval.decision, approval.by], [true, 'runner-auto'])

    // the answer's pieces are joined into one line
    const content = runner.filter((line) => line.kind === 'content').map((line) => (line.data as { text: string }).text)
    assert.ok(content.includes('Task 1 is done.'), `joined content, got ${JSON.stringify(content)}`)

    // the system prompt is in the harness's own record of each request
    const call = runner.find((line) => line.kind === 'inference-call')!.data as { call: { messages: { role: string }[] } }
    assert.equal(call.call.messages[0]?.role, 'system')

    // rebuilt from the log, the model requests are exactly the ones the server received
    const sent = runner.filter((line) => line.source === 'model').map((line) => (line.data as { request: unknown }).request)
    assert.deepEqual(
      sent,
      model.requests.map((request) => request.body)
    )

    // every MCP exchange is there, in the order the server saw them
    const exchanges = runner.filter((line) => line.source === 'mcp').map((line) => (line.data as { method: string }).method)
    assert.deepEqual(
      exchanges,
      mcp.log.map((entry) => entry.method)
    )

    // the report points at the same exchanges, and the key is nowhere
    const last = runner.at(-1)!.data as { toolsHash: string; bridge: { calls: { exchanges: { seq: number }[] }[] } }
    assert.equal(last.toolsHash, (runner.find((line) => line.kind === 'tools')!.data as { hash: string }).hash)
    assert.ok(!text.includes(KEY), 'the model key is not in the log')
    for (const old of ['wire.jsonl', 'model.jsonl', 'runner-report.json']) {
      assert.ok(!existsSync(join(dir, old)), `${old} is not written`)
    }
  } finally {
    await mcp.close()
    await model.close()
    rmSync(dir, { recursive: true })
  }
})

test('a model that cannot be reached is an infra reason, and the report is still the last line', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'sims-attempt-'))
  const mcp = await startFake()
  try {
    const logFile = join(dir, 'events.jsonl')
    const report = await runAttempt(specFor(mcp.url), {
      logFile,
      endpoint: () => {
        throw new Error('BITDEER_API_KEY is not set in SIMS/.env')
      }
    })
    assert.deepEqual(report.infraReasons, ['model setup failed: BITDEER_API_KEY is not set in SIMS/.env'])
    const lines: EventLine[] = readFileSync(logFile, 'utf8')
      .split('\n')
      .filter(Boolean)
      .map((line) => JSON.parse(line))
    assert.deepEqual(
      lines.map((line) => `${line.source}/${line.kind}`),
      ['runner/start', 'runner/error', 'runner/report']
    )
    assert.deepEqual(lines[1].data, { stage: 'model setup', message: 'BITDEER_API_KEY is not set in SIMS/.env' })
  } finally {
    await mcp.close()
    rmSync(dir, { recursive: true })
  }
})
