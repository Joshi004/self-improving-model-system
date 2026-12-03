// Experiment 02: a local model solves a task in the Docker to-do app, through its MCP door.
//
//   cd SIMS/envs/todo && docker compose up -d --build     (then open http://localhost:3100)
//   cd SIMS && nvm use && node experiments/02-todo-mcp.ts
//   DEFER=0 node experiments/02-todo-mcp.ts    (McpPlugin's defer: false: full tool schemas up front)
//
// The bridge lives in runner-ts/bridge.ts (why it exists: docs/03, decision of 2026-12-03).
// Each attempt ends with a label (docs/04, B1), printed, written to runs/<time>_<task>/attempt.json,
// and returned as the exit code: 0 PASS, 2 FAIL, 3 INFRA (our env failed: not usable as data).
// Every HTTP exchange with the env's MCP server is logged next to it in wire.jsonl (docs/04, B2).

import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { Harness, QWEN_35_2B } from '../vendor/qvac-harness/index.ts'
import type { CompletionEvent } from '../vendor/qvac-harness/index.ts'
import { createBridge } from '../runner-ts/bridge.ts'
import { controlClient, type Health, type Verdict } from '../runner-ts/control.ts'
import { EXIT_CODE, label } from '../runner-ts/infra.ts'
import { harnessPin } from '../runner-ts/provenance.ts'
import { jsonlWriter } from '../runner-ts/wire.ts'

const TASK = 'todo/001'
const PROMPT = 'Mark every overdue task in my Home list as done.'
const env = readEnv(new URL('../envs/todo/.env', import.meta.url))
const MCP_URL = `http://localhost:${env.TODO_MCP_PORT}/mcp`
const CONTROL_URL = `http://localhost:${env.TODO_CONTROL_PORT}`
const DEFER = process.env.DEFER !== '0'
const model = QWEN_35_2B

const started = new Date()
// the attempt's id is its directory name under runs/
const attemptId = `${started.toISOString().replace(/[:.]/g, '-')}_${TASK.replace('/', '-')}`
const dir = new URL(`../runs/${attemptId}/`, import.meta.url)
mkdirSync(dir, { recursive: true })
const wireFile = new URL('wire.jsonl', dir)

const control = controlClient(CONTROL_URL, env.SIMS_CONTROL_TOKEN)
const bridge = createBridge({
  name: 'todo',
  url: MCP_URL,
  expectedTools: 5,
  defer: DEFER,
  wire: { attempt: attemptId, write: jsonlWriter(wireFile) }
})
const errors: string[] = []
let postHealth: Health | undefined
let verdict: Verdict | undefined
let toolCalls = 0

console.log(`\n=== ${TASK} (${model}) ===\nuser: ${PROMPT}\n`)

// --- one attempt: health, reset, tools, model, health, verify --------------------------------

const preHealth = await control.health()
if (preHealth.ok && (await step('reset', () => control.reset()))) {
  const tools = await step('bridge setup', () => bridge.tools())
  if (tools) {
    console.log(`tools: ${tools.map((t) => `${t.name}${t.defer ? ' (deferred)' : ''}`).join(', ')}\n`)
    const harness = new Harness()
    await step('run', async () => {
      try {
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
      } finally {
        await harness.close()
      }
    })

    postHealth = await control.health()
    // still judged when the env is unhealthy afterwards, for debugging; the label says INFRA
    verdict = await step('verify', () => control.verify(TASK))
  }
}

// --- the label ------------------------------------------------------------------------------

const report = bridge.report()
const result = label({ preHealth, postHealth, bridge: report, errors, verdict })

if (verdict) {
  const { targets, done_now } = verdict.details
  console.log(`\n\nverifier: ${verdict.passed ? 'PASS' : 'FAIL'}  targets ${JSON.stringify(targets)}, done now ${JSON.stringify(done_now)}`)
  for (const reason of verdict.reasons) console.log(`  - ${reason}`)
  for (const warning of verdict.warnings) console.log(`  ! warning: ${warning}`)
}

const outcomes = report.calls.map((call) => call.outcome)
console.log(`\nattempt: ${result.label}`)
for (const reason of result.reasons) console.log(`  ! ${reason}`)
console.log(
  `${toolCalls} tool calls (${outcomes.filter((o) => o === 'tool_error').length} tool errors, ` +
    `${outcomes.filter((o) => o === 'infra').length} infra), ${((Date.now() - started.getTime()) / 1000).toFixed(1)} s`
)

const attempt = {
  attemptId,
  task: TASK,
  model,
  prompt: PROMPT,
  defer: DEFER,
  // which tool definitions the model saw (docs/04, B3): the full list is in bridge.tools
  toolsHash: report.tools?.hash ?? null,
  harness: harnessPin(),
  startedAt: started.toISOString(),
  durationMs: Date.now() - started.getTime(),
  label: result.label,
  reasons: result.reasons,
  verdict: verdict ?? null,
  health: { before: preHealth, after: postHealth ?? null },
  toolCalls,
  // one line per HTTP exchange; an exchange's `seq` in bridge.setup / bridge.calls finds its line
  wire: 'wire.jsonl',
  bridge: report
}
writeFileSync(new URL('attempt.json', dir), JSON.stringify(attempt, null, 2) + '\n')
console.log(`written: ${new URL('attempt.json', dir).pathname}`)
console.log(`         ${wireFile.pathname}`)
process.exit(EXIT_CODE[result.label])

// --- helpers -------------------------------------------------------------------------------

// Runs one stage; a failure is recorded as an infra reason and stops the attempt.
async function step<T>(name: string, run: () => Promise<T>): Promise<T | undefined> {
  try {
    return (await run()) ?? (true as T)
  } catch (err) {
    errors.push(`${name} failed: ${err instanceof Error ? err.message : String(err)}`)
    return undefined
  }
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
