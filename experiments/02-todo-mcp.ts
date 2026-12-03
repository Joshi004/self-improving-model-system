// Experiment 02: a local model solves a task in the Docker to-do app, through its MCP door.
//
//   cd SIMS/envs/todo && docker compose up -d --build     (then open http://localhost:3100)
//   cd SIMS && nvm use && node experiments/02-todo-mcp.ts
//   DEFER=0 node experiments/02-todo-mcp.ts    (McpPlugin's defer: false: full tool schemas up front)
//
// The bridge (decided 2026-12-03, see docs/03): qvac-harness refuses MCP servers on localhost
// or private addresses, so McpPlugin cannot reach the env. We build the tools with McpPlugin's
// OWN code (listServerTools + serverTool), so the model sees exactly what it would see in
// deployment: names like todo__complete_task, the server's descriptions, and deferred loading
// through tool_search. Only the transport underneath is swapped: each call goes through a fetch
// that reaches this one fixed URL and nothing else. The harness's guard stays on for every
// other tool.

import { readFileSync } from 'node:fs'
import { Harness, QWEN_35_2B } from '../vendor/qvac-harness/index.ts'
import type { CompletionEvent, ToolDefinition } from '../vendor/qvac-harness/index.ts'
// Internal to the harness (not its public API): re-check these on every pin bump.
import { listServerTools, serverTool } from '../vendor/qvac-harness/plugins/mcp/server.ts'
import type { McpServerConfig } from '../vendor/qvac-harness/plugins/mcp/server.ts'

const TASK = 'todo/001'
const PROMPT = 'Mark every overdue task in my Home list as done.'
const env = readEnv(new URL('../envs/todo/.env', import.meta.url))
const MCP_URL = `http://localhost:${env.TODO_MCP_PORT}/mcp`
const CONTROL_URL = `http://localhost:${env.TODO_CONTROL_PORT}`
const model = QWEN_35_2B

// --- the bridge ----------------------------------------------------------------------------

// A fetch that reaches only the env's MCP endpoint. McpPlugin's code calls it in place of the
// harness's guarded fetch; it refuses every other URL.
const pinnedFetch = (async (input: string | URL, init: Record<string, unknown> = {}) => {
  const url = new URL(String(input))
  if (url.href !== new URL(MCP_URL).href) {
    throw new Error(`bridge refuses ${url.href}: only ${MCP_URL} is allowed`)
  }
  // the harness passes Bare's AbortSignal; Node's fetch wants its own
  const controller = new AbortController()
  const signal = init.signal as { aborted?: boolean; addEventListener?: Function } | undefined
  if (signal?.aborted) controller.abort()
  signal?.addEventListener?.('abort', () => controller.abort())
  return fetch(url, { ...init, signal: controller.signal } as RequestInit)
}) as never

// McpPlugin's default is deferred: the model sees tool names and loads schemas via tool_search.
const DEFER = process.env.DEFER !== '0'
const server: McpServerConfig = DEFER ? { name: 'todo', url: MCP_URL } : { name: 'todo', url: MCP_URL, defer: false }

async function bridgeTools(): Promise<ToolDefinition[]> {
  const listed = await listServerTools(server, {
    fetch: pinnedFetch,
    credentialStore: undefined,
    timeoutMs: 10_000
  })
  if (listed.length !== 5) {
    throw new Error(`expected 5 tools from ${MCP_URL}, got ${listed.length}`)
  }

  return listed.map((tool) => {
    const shaped = serverTool(server, tool, undefined)
    const { egress: _egress, ...rest } = shaped // the egress hook would refuse localhost
    return {
      ...rest,
      execute: (args, ctx) => shaped.execute(args, { ...ctx, fetch: pinnedFetch })
    } as ToolDefinition
  })
}

// --- one attempt ---------------------------------------------------------------------------

await control('/reset')
const tools = await bridgeTools()
console.log(`tools: ${tools.map((t) => `${t.name}${t.defer ? ' (deferred)' : ''}`).join(', ')}`)
console.log(`\n=== ${TASK} (${model}) ===\nuser: ${PROMPT}\n`)

const harness = new Harness()
const started = Date.now()
let toolCalls = 0
for await (const event of harness.completion({
  model,
  messages: [{ role: 'user', content: PROMPT }],
  tools,
  // every MCP tool is a write that asks; here the runner allows and records it
  approve: async (call) => {
    console.log(`  [approve] ${call.name} ${JSON.stringify(call.arguments)} -> yes`)
    return true
  }
})) {
  if (event.type === 'tool-call') toolCalls++
  show(event)
}
await harness.close()

const verdict = (await control('/verify', { task: TASK })) as {
  passed: boolean
  reasons: string[]
  warnings: string[]
  details: Record<string, unknown>
}
const { targets, done_now } = verdict.details
console.log(`\n\nverifier: ${verdict.passed ? 'PASS' : 'FAIL'}  targets ${JSON.stringify(targets)}, done now ${JSON.stringify(done_now)}`)
for (const reason of verdict.reasons) console.log(`  - ${reason}`)
for (const warning of verdict.warnings) console.log(`  ! warning: ${warning}`)
console.log(`${toolCalls} tool calls, ${((Date.now() - started) / 1000).toFixed(1)} s`)
process.exit(0)

// --- helpers -------------------------------------------------------------------------------

async function control(path: string, body?: unknown): Promise<unknown> {
  const response = await fetch(`${CONTROL_URL}${path}`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${env.SIMS_CONTROL_TOKEN}`, 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body)
  })
  if (!response.ok) throw new Error(`control ${path}: ${response.status} ${await response.text()}`)
  return response.json()
}

function readEnv(file: URL): Record<string, string> {
  const pairs = readFileSync(file, 'utf8')
    .split('\n')
    .filter((line) => /^[A-Z_]+=/.test(line))
    .map((line) => line.split(/=(.*)/s).slice(0, 2) as [string, string])
  return Object.fromEntries(pairs)
}

function show(event: CompletionEvent): void {
  switch (event.type) {
    case 'thinking':
      // the model's reasoning, dimmed, each line marked [think]
      process.stdout.write(`\x1b[2m${event.text.replace(/\n/g, '\n  [think] ')}\x1b[0m`)
      break
    case 'content':
      process.stdout.write(event.text)
      break
    case 'tool-call':
      console.log(`\n  [tool-call]   ${event.name} ${JSON.stringify(event.args)}`)
      break
    case 'tool-result':
      console.log(`  [tool-result] ${event.name} -> ${JSON.stringify(event.result).slice(0, 200)}`)
      break
    case 'metrics':
      console.log(
        `\n  [metrics] ${event.totalTokens} tokens, ${event.durationMs} ms` +
          (event.tokensPerSecond ? `, ${event.tokensPerSecond.toFixed(1)} tok/s` : '')
      )
      break
    case 'error':
      console.log(`\n  [error] ${event.code ?? ''} ${event.message}`)
      break
  }
}
