import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { toSdkTool, type ToolExecuteContext } from '../../../vendor/qvac-harness/index.ts'
import { BridgeSetupError, capped, createBridge, headerSubset, INFRA_META, type WireLine } from '../bridge.ts'
import { type FakeOptions, startFake, type Fake } from './fake-mcp.ts'

let fake: Fake | undefined
afterEach(async () => {
  await fake?.close()
  fake = undefined
})

// Each test gets its own server, and so its own URL: McpPlugin caches sessions per URL.
async function bridgeOn(
  options: FakeOptions = {},
  timeoutMs?: number,
  wire: { wireBodyLimit?: number; write?: (line: WireLine) => void } = {}
) {
  fake = await startFake(options)
  const lines: WireLine[] = []
  const bridge = createBridge({
    name: 'todo',
    url: fake.url,
    expectedTools: (options.tools ?? ['complete_task', 'list_tasks']).map((name) => `todo__${name}`),
    timeoutMs,
    wire: { attempt: 'a1', write: wire.write ?? ((line) => lines.push(line)) },
    wireBodyLimit: wire.wireBodyLimit
  })
  const tools = await bridge.tools()
  const call = (args: Record<string, unknown> = { task_id: 5 }, callId = 'c1') =>
    tools.find((tool) => tool.name === 'todo__complete_task')!.execute(args, { callId } as ToolExecuteContext)
  return { bridge, tools, call, lines }
}

test('tools keep McpPlugin shaping, minus the egress hook', async () => {
  const { tools } = await bridgeOn()
  assert.deepEqual(tools.map((tool) => tool.name), ['todo__complete_task', 'todo__list_tasks'])
  for (const tool of tools) {
    assert.equal(tool.defer, true)
    assert.equal(tool.group, 'todo')
    assert.equal(tool.toolset, 'mcp-call')
    assert.equal(tool.egress, undefined)
  }
})

test('a normal call, through the first-call session handshake, is ok', async () => {
  const { bridge, call } = await bridgeOn({ replies: { complete_task: () => ({ text: '{"done":true}' }) } })
  assert.deepEqual(await call(), { status: 200, body: '{"done":true}' })
  const report = bridge.report()
  assert.equal(report.infra.ok, true)
  const [record] = report.calls
  assert.equal(record.outcome, 'ok')
  assert.equal(record.callId, 'c1')
  // no session cached at setup: 400, then initialize, then the retried call
  assert.deepEqual(
    record.exchanges.map((e) => [e.method, e.status]),
    [['tools/call', 400], ['initialize', 200], ['notifications/initialized', 202], ['tools/call', 200]]
  )
})

test("the model's own mistake is a tool_error, not infra", async () => {
  const { bridge, call } = await bridgeOn({ replies: { complete_task: () => ({ error: 'Error: no task with id 99' }) } })
  assert.deepEqual(await call({ task_id: 99 }), { status: 200, error: 'Error: no task with id 99' })
  assert.equal(bridge.report().calls[0].outcome, 'tool_error')
  assert.equal(bridge.report().infra.ok, true)
})

test('an env-marked failure is infra, and the model never sees the marker', async () => {
  const meta = { [INFRA_META]: { kind: 'backend_unreachable', detail: 'POST /tasks/5/complete: ConnectError' } }
  const { bridge, call } = await bridgeOn({
    replies: { complete_task: () => ({ error: 'Error executing tool complete_task', meta }) }
  })
  const output = await call()
  assert.deepEqual(output, { status: 200, error: 'Error executing tool complete_task' })
  assert.ok(!JSON.stringify(output).includes(INFRA_META))
  const { calls, infra } = bridge.report()
  assert.deepEqual(calls[0].infra, { source: 'env', kind: 'backend_unreachable', detail: 'POST /tasks/5/complete: ConnectError' })
  assert.equal(infra.ok, false)
  assert.match(infra.reasons[0], /^todo__complete_task \(c1\): env backend_unreachable: /)
})

test('an HTTP 500 is infra', async () => {
  const { bridge, call } = await bridgeOn({ replies: { complete_task: () => ({ httpStatus: 500, body: 'boom' }) } })
  await call()
  assert.equal(bridge.report().calls[0].infra?.kind, 'http_status')
})

test('a JSON-RPC error is infra', async () => {
  const { bridge, call } = await bridgeOn({ replies: { complete_task: () => ({ rpcError: 'internal error' }) } })
  await call()
  assert.deepEqual(bridge.report().calls[0].infra, { source: 'bridge', kind: 'rpc_error', detail: 'internal error' })
})

test('a dropped connection is infra (transport)', async () => {
  const { bridge, call } = await bridgeOn({ replies: { complete_task: () => ({ drop: true }) } })
  const output = (await call()) as { code: string }
  assert.equal(output.code, 'transport')
  assert.equal(bridge.report().calls[0].infra?.kind, 'transport')
})

test('a slow answer times out as the harness would report it', async () => {
  const { bridge, call } = await bridgeOn({ replies: { complete_task: () => ({ delayMs: 2_000, then: { text: 'late' } }) } }, 300)
  assert.deepEqual(await call(), { error: 'request timed out', code: 'timeout' })
  assert.equal(bridge.report().calls[0].infra?.kind, 'timeout')
})

test("the bridge's pinned fetch replaces the one the harness passes", async () => {
  const { tools } = await bridgeOn()
  const execute = tools[0].execute
  // the harness hands the tool a ctx; whatever fetch it carries is replaced by the bridge's
  const output = await execute({ task_id: 1 }, { fetch: () => Promise.reject(new Error('not this one')) } as never)
  assert.deepEqual(output, { status: 200, body: 'ok' })
})

const TWO = ['todo__complete_task', 'todo__list_tasks']

test("the env's tools that the task doesn't allow are dropped: never offered, not in the hash", async () => {
  fake = await startFake({ tools: ['complete_task', 'list_tasks', 'delete_everything'] })
  const bridge = createBridge({ name: 'todo', url: fake.url, expectedTools: TWO })
  const tools = await bridge.tools()
  assert.deepEqual(tools.map((tool) => tool.name).sort(), TWO)
  const record = bridge.report().tools!
  assert.deepEqual(record.rendered.map((tool) => tool.name).sort(), TWO)
  // the server's own listing is kept whole, for the record
  assert.equal(record.server.length, 3)

  // the hash covers only what the model was offered: the same as from an env without the extra tool
  await fake.close()
  fake = await startFake({ tools: ['complete_task', 'list_tasks'] })
  const plain = createBridge({ name: 'todo', url: fake.url, expectedTools: TWO })
  await plain.tools()
  assert.equal(plain.report().tools!.hash, record.hash)
})

test('setup fails loudly when the env lacks a tool the task allows, or the server is unreachable', async () => {
  fake = await startFake({ tools: ['complete_task', 'list_tasks', 'delete_everything'] })
  await assert.rejects(
    createBridge({ name: 'todo', url: fake.url, expectedTools: [...TWO, 'todo__delete_everything', 'todo__archive'] }).tools(),
    (err: Error) => err instanceof BridgeSetupError && /lack the task's: missing todo__archive$/.test(err.message)
  )
  // the same number of tools is not enough: the names must match
  await assert.rejects(
    createBridge({ name: 'todo', url: fake.url, expectedTools: [...TWO, 'todo__archive'] }).tools(),
    (err: Error) => err instanceof BridgeSetupError && /missing todo__archive$/.test(err.message)
  )
  await assert.rejects(
    createBridge({ name: 'todo', url: 'http://127.0.0.1:9/mcp', expectedTools: TWO, setupTimeoutMs: 1_000 }).tools(),
    BridgeSetupError
  )
})

// --- the wire log ---------------------------------------------------------------------------

test('the wire log shows setup and the full first-call handshake, joined by callId and seq', async () => {
  const { bridge, call, lines } = await bridgeOn({ replies: { complete_task: () => ({ text: '{"done":true}' }) } })
  await call()

  const setup = lines.filter((line) => line.phase === 'setup')
  const calls = lines.filter((line) => line.phase === 'call')
  assert.deepEqual(
    setup.map((line) => [line.method, line.response?.status, line.callId, line.tool]),
    [
      ['initialize', 200, null, null],
      ['notifications/initialized', 202, null, null],
      ['tools/list', 200, null, null]
    ]
  )
  assert.deepEqual(
    calls.map((line) => [line.method, line.response?.status, line.callId, line.tool]),
    [
      ['tools/call', 400, 'c1', 'todo__complete_task'],
      ['initialize', 200, 'c1', 'todo__complete_task'],
      ['notifications/initialized', 202, 'c1', 'todo__complete_task'],
      ['tools/call', 200, 'c1', 'todo__complete_task']
    ]
  )
  assert.deepEqual(lines.map((line) => line.seq), [1, 2, 3, 4, 5, 6, 7])
  for (const line of lines) {
    assert.equal(line.v, 1)
    assert.equal(line.attempt, 'a1')
    assert.equal(line.error, null)
    assert.ok(Date.parse(line.endedAt) >= Date.parse(line.startedAt))
  }

  // the session the retry opened is the one the retried call carries
  const [first, init, , retried] = calls
  assert.equal(first.request.headers['mcp-session-id'], undefined)
  const session = init.response?.headers['mcp-session-id']
  assert.ok(session)
  assert.equal(retried.request.headers['mcp-session-id'], session)
  assert.deepEqual(JSON.parse(retried.request.body).params, { name: 'complete_task', arguments: { task_id: 5 } })
  assert.match(retried.response!.body, /\{\\"done\\":true\}/)
  assert.equal(retried.response!.headers['content-type'], 'text/event-stream')

  // the report's exchange summary points at the same lines
  assert.deepEqual(bridge.report().calls[0].exchanges.map((e) => e.seq), calls.map((line) => line.seq))
  assert.deepEqual(bridge.report().setup.map((e) => e.seq), setup.map((line) => line.seq))
})

test('long bodies are cut in the wire log only', async () => {
  const big = 'x'.repeat(5_000)
  const { call, lines } = await bridgeOn({ replies: { complete_task: () => ({ text: big }) } }, undefined, { wireBodyLimit: 1_024 })
  assert.deepEqual(await call(), { status: 200, body: big })
  const answer = lines.at(-1)!.response!
  assert.equal(answer.truncated, true)
  assert.ok(answer.bytes > 5_000)
  assert.equal(Buffer.byteLength(answer.body), 1_024)
  assert.equal(lines.at(-1)!.request.truncated, false)
})

test('a body is cut on a character boundary', () => {
  assert.deepEqual(capped('aé', 2), { body: 'a', bytes: 3, truncated: true })
  assert.deepEqual(capped('aé', 3), { body: 'aé', bytes: 3, truncated: false })
})

test('an exchange with no answer is logged with its error', async () => {
  const { call, lines } = await bridgeOn({ replies: { complete_task: () => ({ drop: true }) } })
  await call()
  const dropped = lines.at(-1)!
  assert.equal(dropped.method, 'tools/call')
  assert.equal(dropped.response, null)
  assert.match(dropped.error!, /fetch failed/)
})

test('a timed-out exchange is logged as a timeout', async () => {
  const { call, lines } = await bridgeOn({ replies: { complete_task: () => ({ delayMs: 2_000, then: { text: 'late' } }) } }, 300)
  await call()
  assert.equal(lines.at(-1)!.response, null)
  assert.equal(lines.at(-1)!.error, 'timeout')
})

test('only protocol headers are kept and secrets are redacted', () => {
  const expected = { 'content-type': 'application/json', 'mcp-session-id': 's1', authorization: '[redacted]' }
  const record = { 'Content-Type': 'application/json', 'mcp-session-id': 's1', Authorization: 'Bearer t', 'x-other': 'y' }
  assert.deepEqual(headerSubset(record), expected)
  assert.deepEqual(headerSubset(Object.entries(record)), expected)
  assert.deepEqual(headerSubset(new Headers(record)), expected)
})

test('a failed wire write leaves the tool result alone and makes the attempt infra', async () => {
  const { bridge, call } = await bridgeOn({}, undefined, {
    write: () => {
      throw new Error('disk full')
    }
  })
  assert.deepEqual(await call(), { status: 200, body: 'ok' })
  const { calls, infra } = bridge.report()
  assert.equal(calls[0].outcome, 'ok')
  assert.equal(infra.ok, false)
  assert.deepEqual(infra.reasons, ['bridge wire: disk full'])
})

// --- the tool definitions the model saw ------------------------------------------------------

test('the report keeps the rendered definitions the model saw, and the server listing as sent', async () => {
  const { bridge, tools } = await bridgeOn()
  const record = bridge.report().tools!
  assert.deepEqual(record.rendered, tools.map((tool) => toSdkTool(tool)))
  const [rendered] = record.rendered as unknown as {
    name: string
    deferLoading?: boolean
    parameters: { properties: Record<string, unknown>; required: string[] }
  }[]
  // the harness's form, not the raw schema: an intent field first, and deferred
  assert.equal(rendered.name, 'todo__complete_task')
  assert.equal(rendered.deferLoading, true)
  assert.deepEqual(rendered.parameters.required, ['intent', 'task_id'])
  assert.deepEqual(
    (record.server as { name: string }[]).map((entry) => entry.name),
    ['complete_task', 'list_tasks']
  )
  assert.deepEqual((record.server[0] as { inputSchema: unknown }).inputSchema, {
    type: 'object',
    properties: { task_id: { type: 'integer' } },
    required: ['task_id']
  })
  assert.match(record.hash, /^sha256:[0-9a-f]{64}$/)
})

test('the tools hash does not depend on the port, and changes with a description', async () => {
  const first = (await bridgeOn()).bridge.report().tools!.hash
  await fake!.close()
  const second = (await bridgeOn()).bridge.report().tools!.hash
  await fake!.close()
  const edited = (await bridgeOn({ descriptions: { list_tasks: 'Lists tasks.' } })).bridge.report().tools!.hash
  assert.equal(first, second)
  assert.notEqual(first, edited)
})

test('setup fails when the harness drops a listed tool it cannot read', async () => {
  fake = await startFake({ extraListed: [{ name: 'broken', inputSchema: 'not a schema' }] })
  const bridge = createBridge({ name: 'todo', url: fake.url, expectedTools: TWO })
  await assert.rejects(bridge.tools(), (err: Error) => err instanceof BridgeSetupError && /dropped .*: broken$/.test(err.message))
  assert.equal(bridge.report().tools, null)
})
