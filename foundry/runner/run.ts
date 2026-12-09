// Foundry's runner: one attempt's model loop, and nothing else.
//
//   node foundry/runner/run.ts runs/<attempt>/spec.json
//
// Started by Foundry control (`uv run foundry run <task>`, src/foundry/attempt.py), which has already
// checked the env, reset it and read its date, and which verifies and labels the attempt after this
// exits. The runner never holds the control token: it reaches only the env's MCP door (the bridge,
// foundry/runner/bridge.ts) and, for a remote model, Bitdeer (foundry/runner/openai-round.ts).
//
// It writes next to spec.json:
//   wire.jsonl          every HTTP exchange with the MCP server
//   model.jsonl         every remote model request and answer
//   runner-report.json  what it saw go wrong on our side (infraReasons), the bridge and model reports,
//                       the tool definitions' hash, the harness commit; control reads it to label
// and prints the model's turns to stdout as they arrive, for whoever watches.
//
// Exit code: 0 once the report is written, whatever happened in the run (control decides the label);
// 1 when there is no spec to run.

import { writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { Harness } from '../../vendor/qvac-harness/index.ts'
import type { CompletionEvent } from '../../vendor/qvac-harness/index.ts'
import { createBridge, type BridgeReport } from './bridge.ts'
import { frozenClock, localIso, type FrozenClock } from './clock.ts'
import { bitdeerEndpoint, openaiRound, type ModelReport, type RemoteRound } from './openai-round.ts'
import { harnessPin, type HarnessPin } from './provenance.ts'
import { readSpec, type Spec } from './spec.ts'
import { jsonlWriter } from './wire.ts'

export const REPORT_VERSION = 1
export const REPORT_FILE = 'runner-report.json'

export interface RunnerReport {
  readonly v: typeof REPORT_VERSION
  readonly attemptId: string
  // every reason the attempt says nothing about the model, from the runner's side: its own failed
  // stages, then the bridge's and the model's infra reasons. Empty for a clean run.
  readonly infraReasons: string[]
  readonly toolCalls: number
  // which tool definitions the model saw; the full list is in bridge.tools
  readonly toolsHash: string | null
  // the date the user turn was stamped with
  readonly clock: { readonly today: string; readonly stampedAt: string } | null
  readonly harness: HarnessPin
  readonly startedAt: string
  readonly durationMs: number
  readonly wire: string
  readonly modelLog: string | null
  readonly bridge: BridgeReport
  readonly modelReport: ModelReport | null
}

const specFile = process.argv[2]
if (!specFile) {
  console.error('usage: node foundry/runner/run.ts runs/<attempt>/spec.json')
  process.exit(1)
}

let spec: Spec
try {
  spec = readSpec(specFile)
} catch (err) {
  console.error(`runner: cannot read the spec: ${err instanceof Error ? err.message : String(err)}`)
  process.exit(1)
}

const dir = new URL('./', pathToFileURL(resolve(specFile)))
const started = new Date()
const errors: string[] = []
const remote = spec.model.type === 'remote' ? spec.model.remote : null
const model = spec.model.type === 'remote' ? spec.model.remote.student : spec.model.local.id
const wireFile = new URL('wire.jsonl', dir)
const modelFile = new URL('model.jsonl', dir)

const bridge = createBridge({
  name: spec.mcp.name,
  url: spec.mcp.url,
  // the env must list exactly the task's tools; comparing their names is phase 2.4
  expectedTools: spec.tools.length,
  defer: spec.run.defer,
  wire: { attempt: spec.attemptId, write: jsonlWriter(wireFile) }
})
let rounds: RemoteRound | undefined
let clock: FrozenClock | undefined
let toolCalls = 0

try {
  clock = await step('clock', async () => frozenClock(spec.today))
  // the key comes from the environment control started us with, and goes nowhere but Bitdeer
  rounds = remote
    ? await step('model setup', async () =>
        openaiRound(remote, {
          endpoint: bitdeerEndpoint(process.env),
          log: { attempt: spec.attemptId, write: jsonlWriter(modelFile) }
        })
      )
    : undefined
  const ready = clock !== undefined && (!remote || rounds !== undefined)
  const tools = ready ? await step('bridge setup', () => bridge.tools()) : undefined
  if (clock && tools) {
    console.log(`today: ${clock.today} (the env's), stamped ${localIso(clock.at)}`)
    console.log(`tools: ${tools.map((t) => `${t.name}${t.defer ? ' (deferred)' : ''}`).join(', ')}\n`)
    const { now } = clock
    const harness = new Harness()
    await step('run', async () => {
      try {
        for await (const event of harness.completion({
          model,
          messages: [{ role: 'user', content: spec.prompt }],
          tools,
          // the world's date, not the machine's
          now,
          maxToolRounds: spec.run.maxToolRounds,
          // the remote model summarises at the student's window (harness ADR 2026-12-05)
          ...(remote &&
            rounds && {
              agent: { ctxSize: remote.ctxSize },
              modelRound: rounds.port,
              modelRoundSummary: rounds.summary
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
  }
} catch (err) {
  errors.push(`runner crashed: ${err instanceof Error ? err.message : String(err)}`)
} finally {
  const bridgeReport = bridge.report()
  const modelReport = rounds?.report() ?? null
  const report: RunnerReport = {
    v: REPORT_VERSION,
    attemptId: spec.attemptId,
    infraReasons: [...errors, ...bridgeReport.infra.reasons, ...(modelReport?.infra.reasons ?? [])],
    toolCalls,
    toolsHash: bridgeReport.tools?.hash ?? null,
    clock: clock ? { today: clock.today, stampedAt: localIso(clock.at) } : null,
    harness: harnessPin(),
    startedAt: started.toISOString(),
    durationMs: Date.now() - started.getTime(),
    wire: 'wire.jsonl',
    modelLog: remote ? 'model.jsonl' : null,
    bridge: bridgeReport,
    modelReport
  }
  writeFileSync(new URL(REPORT_FILE, dir), JSON.stringify(report, null, 2) + '\n')
}

process.exit(0)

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
