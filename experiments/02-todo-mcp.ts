// Experiment 02: a model solves a task in the Docker to-do app, through its MCP door.
//
//   cd SIMS/envs/todo && docker compose up -d --build     (then open http://localhost:3100)
//   cd SIMS && nvm use && node experiments/02-todo-mcp.ts
//   DEFER=0 node experiments/02-todo-mcp.ts    (McpPlugin's defer: false: full tool schemas up front)
//   MODEL=glm-5.3 node experiments/02-todo-mcp.ts   (this run only: another model from config/runner.json)
//   TASK=todo/002 node experiments/02-todo-mcp.ts     (another task; its prompt is tasks/<task>/prompt.txt)
//
// The bridge lives in runner-ts/bridge.ts (why it exists: docs/03, decision of 2026-12-03).
// Each attempt ends with a label (docs/04, B1), printed, written to runs/<time>_<task>/attempt.json,
// and returned as the exit code: 0 PASS, 2 FAIL, 3 INFRA (our env failed: not usable as data).
// Every HTTP exchange with the env's MCP server is logged next to it in wire.jsonl (docs/04, B2).
// The model comes from config/runner.json ("model": "local" or a remote entry; config/README.md).
// A remote model answers each round while the harness runs the loop for its student (docs/03,
// Phase 1.5); every model request is logged in model.jsonl.
// The harness clock is frozen at the env's "today" (runner-ts/clock.ts), so the date the model is
// shown, the tools' date and the verifier's date are one, whatever day the test runs.

import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { Harness } from '../vendor/qvac-harness/index.ts'
import type { CompletionEvent } from '../vendor/qvac-harness/index.ts'
import { createBridge } from '../runner-ts/bridge.ts'
import { readEnvFile } from '../runner-ts/dotenv.ts'
import { frozenClock, localIso, worldToday, type FrozenClock } from '../runner-ts/clock.ts'
import { controlClient, type Health, type Verdict } from '../runner-ts/control.ts'
import { EXIT_CODE, label } from '../runner-ts/infra.ts'
import { loadRunnerConfig, selectedModel } from '../runner-ts/models.ts'
import { bitdeerEndpoint, openaiRound } from '../runner-ts/openai-round.ts'
import { harnessPin } from '../runner-ts/provenance.ts'
import { jsonlWriter } from '../runner-ts/wire.ts'

const TASK = process.env.TASK?.trim() || 'todo/001'
const PROMPT = readFileSync(new URL(`../tasks/${TASK}/prompt.txt`, import.meta.url), 'utf8').trim()
const env = readEnvFile(new URL('../envs/todo/.env', import.meta.url))
const MCP_URL = `http://localhost:${env.TODO_MCP_PORT}/mcp`
const CONTROL_URL = `http://localhost:${env.TODO_CONTROL_PORT}`
const API_URL = `http://localhost:${env.TODO_API_PORT}`
const DEFER = process.env.DEFER !== '0'
const choice = selectedModel(loadRunnerConfig(), process.env.MODEL)
const remote = choice.type === 'remote' ? choice.remote : null
const model = choice.type === 'remote' ? choice.remote.student : choice.local.id

const started = new Date()
// the attempt's id is its directory name under runs/
const attemptId = `${started.toISOString().replace(/[:.]/g, '-')}_${TASK.replace('/', '-')}`
const dir = new URL(`../runs/${attemptId}/`, import.meta.url)
mkdirSync(dir, { recursive: true })
const wireFile = new URL('wire.jsonl', dir)
const modelFile = new URL('model.jsonl', dir)

const control = controlClient(CONTROL_URL, env.SIMS_CONTROL_TOKEN)
const bridge = createBridge({
  name: 'todo',
  url: MCP_URL,
  expectedTools: 6,
  defer: DEFER,
  wire: { attempt: attemptId, write: jsonlWriter(wireFile) }
})
// the key is read from SIMS's own .env only, and goes nowhere but Bitdeer (model-access skill)
const rounds =
  remote &&
  openaiRound(remote, {
    endpoint: bitdeerEndpoint(readEnvFile(new URL('../.env', import.meta.url))),
    log: { attempt: attemptId, write: jsonlWriter(modelFile) }
  })
const errors: string[] = []
let postHealth: Health | undefined
let verdict: Verdict | undefined
let clock: FrozenClock | undefined
// each summary the remote model wrote when the run reached the student window (notes04 §3)
const folds: { round: number; summary: string }[] = []
let toolCalls = 0

const shown =
  (remote ? `${remote.remoteId} as ${model}, ${remote.ctxSize} window` : model) +
  (choice.source === 'config' ? ', from config/runner.json' : ', MODEL override')
console.log(`\n=== ${TASK} (${shown}) ===\nuser: ${PROMPT}\n`)

// --- one attempt: health, reset, tools, model, health, verify --------------------------------

const preHealth = await control.health()
if (preHealth.ok && (await step('reset', () => control.reset()))) {
  clock = await step('world today', async () => frozenClock(await worldToday(API_URL)))
  const tools = clock && (await step('bridge setup', () => bridge.tools()))
  if (clock && tools) {
    console.log(`today: ${clock.today} (the env's), stamped ${localIso(clock.at)}`)
    const { now } = clock
    console.log(`tools: ${tools.map((t) => `${t.name}${t.defer ? ' (deferred)' : ''}`).join(', ')}\n`)
    const harness = new Harness()
    await step('run', async () => {
      try {
        for await (const event of harness.completion({
          model,
          messages: [{ role: 'user', content: PROMPT }],
          tools,
          // the world's date, not the machine's
          now,
          // the remote model summarises at the student's window (harness ADR 2026-12-05)
          ...(remote &&
            rounds && {
              agent: { ctxSize: remote.ctxSize },
              modelRound: rounds.port,
              modelRoundSummary: async (prompt, signal) => {
                const summary = await rounds.summary(prompt, signal)
                if (summary) {
                  folds.push({ round: rounds.report().requests, summary })
                  console.log(`\n\x1b[2m  [summary ${folds.length}, after request ${rounds.report().requests}]\n${summary}\x1b[0m\n`)
                }
                return summary
              }
            }),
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
const modelReport = rounds?.report()
const result = label({ preHealth, postHealth, bridge: report, model: modelReport, errors, verdict, today: clock?.today })

if (verdict) {
  // each task's verifier chooses its details (todo/001: targets, done_now; todo/002: wrong_by_trap)
  const { today: _today, expected: _expected, changes: _changes, ...shown } = verdict.details
  console.log(`\n\nverifier: ${verdict.passed ? 'PASS' : 'FAIL'}  ${JSON.stringify(shown)}`)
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
if (modelReport) {
  const { requests, usage, budgetHit } = modelReport
  console.log(`${requests} model requests: ${usage.prompt} prompt + ${usage.completion} output tokens (${usage.reasoning} thinking)`)
  if (budgetHit) console.log(`  ! ${budgetHit}`)
  console.log(`${folds.length} summaries (window ${modelReport.ctxSize})`)
}

const attempt = {
  attemptId,
  task: TASK,
  model,
  // which entry of config/runner.json ran, and whether MODEL chose it for this run
  modelChoice: { name: choice.name, type: choice.type, source: choice.source },
  // the remote model that answered for `model`, at the window it simulated; null when it ran locally
  remote: remote && { name: remote.name, remoteId: remote.remoteId, ctxSize: remote.ctxSize },
  prompt: PROMPT,
  // the date the user turn was stamped with: the env's today at a fixed hour, never the machine's clock
  clock: clock ? { today: clock.today, stampedAt: localIso(clock.at), source: 'GET /meta/today' } : null,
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
  bridge: report,
  // one line per model request, in order; requests, token totals and infra reasons in modelReport
  modelLog: remote ? 'model.jsonl' : null,
  modelReport: modelReport ?? null,
  // remote runs only: the harness emits no event for a round summary, so the runner records them here
  folds: remote ? folds : null
}
writeFileSync(new URL('attempt.json', dir), JSON.stringify(attempt, null, 2) + '\n')
console.log(`written: ${new URL('attempt.json', dir).pathname}`)
console.log(`         ${wireFile.pathname}`)
if (remote) console.log(`         ${modelFile.pathname}`)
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
