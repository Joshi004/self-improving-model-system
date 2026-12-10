// One attempt end to end through the harness: the fake MCP server stands in for the env, the fake
// OpenAI server for Bitdeer. Checks what the event log holds, and that the model requests rebuilt
// from it are exactly the ones the model server received.

import assert from 'node:assert/strict'
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { CONTEXT_OVERFLOW_MESSAGE } from '../../../vendor/qvac-harness/index.ts'
import type { CompletionEvent } from '../../../vendor/qvac-harness/index.ts'
import { runAttempt } from '../attempt.ts'
import { proxyEndpoint } from '../bitdeer.ts'
import type { EventLine } from '../events.ts'
import { startProxy } from '../model-proxy.ts'
import { parseSpec } from '../spec.ts'
import { startFake } from './fake-mcp.ts'
import { answer, startFakeOpenai } from './fake-openai.ts'

const KEY = 'test-key-never-logged'

function specFor(mcpUrl: string) {
  return parseSpec({
    v: 4,
    attemptId: '2026-12-09T14-02-11Z_todo-001_a3f9c1',
    task: { id: 'todo/001', env: 'todo', hash: 'sha256:abc' },
    prompt: 'Mark task 1 as done.',
    today: '2027-03-15',
    time: '18:30:00',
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
    modelUrl: null,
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

    // the user turn is stamped with the world's date and time from the spec, not the machine's clock
    const user = (model.requests[0].body.messages as { role: string; content: string }[]).find((m) => m.role === 'user')
    assert.match(user?.content ?? '', /\[Current local time: Monday 2027-03-15 18:30:00 /)
    assert.match(report.clock?.stampedAt ?? '', /^2027-03-15T18:30:00[+-]\d\d:\d\d$/)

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

// Phase 2.6: the same attempt sent straight to the model, and through the model proxy with no key in
// the runner, records the same requests and answers. The proxy changes where the key is, nothing else.
test('through the model proxy the log records the same requests and answers as sent directly', async () => {
  const script = () => [
    answer({ thinking: 'Task 1 it is.', calls: [{ id: 'c1', name: 'todo__complete_task', args: ['{"task_id": ', '1}'] }] }),
    answer({ content: ['Task 1 ', 'is done.'] })
  ]
  const runOnce = async (viaProxy: boolean) => {
    const dir = mkdtempSync(join(tmpdir(), 'sims-attempt-'))
    const mcp = await startFake()
    const model = await startFakeOpenai(script())
    const proxy = viaProxy ? await startProxy({ upstream: { baseUrl: model.url, apiKey: KEY }, log: () => {} }) : undefined
    try {
      const logFile = join(dir, 'events.jsonl')
      const report = await runAttempt(specFor(mcp.url), {
        logFile,
        endpoint: () => (proxy ? proxyEndpoint(proxy.url) : { baseUrl: model.url, apiKey: KEY })
      })
      assert.deepEqual(report.infraReasons, [])
      const lines: EventLine[] = readFileSync(logFile, 'utf8')
        .split('\n')
        .filter(Boolean)
        .map((line) => JSON.parse(line))
      const exchanges = lines
        .filter((line) => line.source === 'model')
        .map((line) => {
          const { request, response, error, kind, round } = line.data as Record<string, unknown>
          return { request, response, error, kind, round }
        })
      return { exchanges, received: model.requests }
    } finally {
      await proxy?.close()
      await mcp.close()
      await model.close()
      rmSync(dir, { recursive: true })
    }
  }

  const direct = await runOnce(false)
  const proxied = await runOnce(true)
  assert.equal(proxied.exchanges.length, 2)
  assert.deepEqual(proxied.exchanges, direct.exchanges)
  assert.deepEqual(
    proxied.received.map((r) => r.body),
    direct.received.map((r) => r.body)
  )
  // the model server got the key from the proxy, as it did from the runner before
  assert.ok(proxied.received.every((r) => r.authorization === `Bearer ${KEY}`))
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

// --- the guards (phase 2.4) -----------------------------------------------------------------

type Opts = Record<string, any>

// A harness that emits what the test scripts, so the guards can be tripped without an engine.
function fakeHarness(script: (opts: Opts) => AsyncGenerator<CompletionEvent>) {
  const seen = { closed: false, finished: false }
  const harness = () =>
    ({
      completion: (opts: Opts) =>
        (async function* () {
          try {
            yield* script(opts)
          } finally {
            seen.finished = true
          }
        })(),
      close: async () => {
        seen.closed = true
      }
    }) as never
  return { harness, seen }
}

function inferenceCall(round: number, names: string[]): CompletionEvent {
  return { type: 'inference-call', call: { round, tools: names.map((name) => ({ name })) } } as never
}

const LOCAL = { name: 'local', source: '--model', entry: { type: 'local', id: 'Qwen3.5-2B-Q4_K_M' } }

function localSpec(mcpUrl: string) {
  return parseSpec({ ...JSON.parse(JSON.stringify(specFor(mcpUrl))), v: 4, model: LOCAL })
}

function readLines(logFile: string): EventLine[] {
  return readFileSync(logFile, 'utf8')
    .split('\n')
    .filter(Boolean)
    .map((line) => JSON.parse(line))
}

const noEndpoint = () => {
  throw new Error('a local run needs no endpoint')
}

test('a tool outside the allowlist in an inference call stops the run as infra', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'sims-attempt-'))
  const mcp = await startFake()
  const fake = fakeHarness(async function* () {
    yield inferenceCall(1, ['todo__complete_task', 'todo__list_tasks', 'exec'])
    yield { type: 'content', text: 'never read' } as CompletionEvent
  })
  try {
    const logFile = join(dir, 'events.jsonl')
    const report = await runAttempt(localSpec(mcp.url), { logFile, endpoint: noEndpoint, harness: fake.harness })
    const reason = "tool allowlist (round 1): offered exec, not in the task's tools"
    assert.deepEqual(report.infraReasons, [reason])
    assert.ok(fake.seen.finished && fake.seen.closed, 'the run was stopped and the harness closed')
    // the bridge's setup exchanges aside
    const lines = readLines(logFile).filter((line) => line.source !== 'mcp')
    assert.deepEqual(
      lines.map((line) => `${line.source}/${line.kind}`),
      ['runner/start', 'runner/tools', 'harness/inference-call', 'runner/error', 'runner/report']
    )
    assert.deepEqual(lines[3].data, { stage: 'tool allowlist', message: reason })
  } finally {
    await mcp.close()
    rmSync(dir, { recursive: true })
  }
})

test("the task's tools and tool_search pass the guard", async () => {
  const dir = mkdtempSync(join(tmpdir(), 'sims-attempt-'))
  const mcp = await startFake()
  const fake = fakeHarness(async function* () {
    yield inferenceCall(1, ['todo__complete_task', 'todo__list_tasks', 'tool_search'])
    yield { type: 'content', text: 'Done.' } as CompletionEvent
  })
  try {
    const logFile = join(dir, 'events.jsonl')
    const report = await runAttempt(localSpec(mcp.url), { logFile, endpoint: noEndpoint, harness: fake.harness })
    assert.deepEqual(report.infraReasons, [])
    assert.ok(readLines(logFile).some((line) => line.kind === 'content'))
  } finally {
    await mcp.close()
    rmSync(dir, { recursive: true })
  }
})

test("a local engine's error is infra; a context overflow is the model's", async () => {
  const dir = mkdtempSync(join(tmpdir(), 'sims-attempt-'))
  const mcp = await startFake()
  try {
    for (const [message, reasons] of [
      ['failed to decode next token', ['harness error (Error): failed to decode next token']],
      [CONTEXT_OVERFLOW_MESSAGE, []]
    ] as const) {
      const logFile = join(dir, `events-${reasons.length}.jsonl`)
      const fake = fakeHarness(async function* () {
        yield inferenceCall(1, ['todo__complete_task', 'todo__list_tasks'])
        yield { type: 'error', message, name: 'Error' } as CompletionEvent
      })
      const report = await runAttempt(localSpec(mcp.url), { logFile, endpoint: noEndpoint, harness: fake.harness })
      assert.deepEqual(report.infraReasons, reasons)
      assert.ok(readLines(logFile).some((line) => line.source === 'harness' && line.kind === 'error'), 'the error is logged')
    }
  } finally {
    await mcp.close()
    rmSync(dir, { recursive: true })
  }
})

test('the model round port refuses a request with a tool outside the allowlist before sending it', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'sims-attempt-'))
  const mcp = await startFake()
  const model = await startFakeOpenai([answer({ content: ['never asked'] })])
  // stands in for the harness's round: hands the port a request that offers exec, as an error comes back
  const fake = fakeHarness(async function* (opts) {
    const exec = { name: 'exec', description: 'Run a command.', parameters: { type: 'object', properties: {} } }
    try {
      await opts.modelRound(
        { runId: 'r1', round: 1, kind: 'streaming', attempt: 0, modelId: 'm', history: [], tools: [exec] },
        { signal: new AbortController().signal, emit: () => {}, retake: () => {} }
      )
    } catch (err) {
      yield { type: 'error', message: (err as Error).message, name: 'Error' } as CompletionEvent
    }
  })
  try {
    const logFile = join(dir, 'events.jsonl')
    const report = await runAttempt(specFor(mcp.url), {
      logFile,
      endpoint: () => ({ baseUrl: model.url, apiKey: KEY }),
      harness: fake.harness
    })
    // once, not again as the harness's error
    assert.deepEqual(report.infraReasons, ["tool allowlist (round 1): offered exec, not in the task's tools"])
    assert.equal(model.requests.length, 0, 'nothing reached the model')
  } finally {
    await mcp.close()
    await model.close()
    rmSync(dir, { recursive: true })
  }
})

test('a remote run that reaches its request budget is not infra', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'sims-attempt-'))
  const mcp = await startFake()
  const model = await startFakeOpenai([
    answer({ calls: [{ id: 'c1', name: 'todo__list_tasks', args: ['{}'] }] }),
    answer({ content: ['Never sent.'] })
  ])
  try {
    const logFile = join(dir, 'events.jsonl')
    const raw = JSON.parse(JSON.stringify(specFor(mcp.url)))
    const spec = parseSpec({
      ...raw,
      model: {
        name: 'test',
        source: 'config',
        entry: {
          type: 'remote',
          id: 'vendor/test-model',
          student: 'Qwen3.5-2B-Q4_K_M',
          ctxSize: 8192,
          thinkingRoom: 1000,
          budget: { requests: 1, tokens: 100000 }
        }
      }
    })
    const report = await runAttempt(spec, { logFile, endpoint: () => ({ baseUrl: model.url, apiKey: KEY }) })
    assert.match(report.modelReport!.budgetHit ?? '', /^budget reached/)
    assert.deepEqual(report.infraReasons, [])
  } finally {
    await mcp.close()
    await model.close()
    rmSync(dir, { recursive: true })
  }
})
