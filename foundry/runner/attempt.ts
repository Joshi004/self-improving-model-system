// One attempt's model loop, as the runner runs it (foundry/runner/run.ts is the command around it).
//
// Everything it sees goes into the attempt's event log (foundry/runner/events.ts), from the seq
// control gave it in spec.json:
//   runner   start, tools (the definitions the model was offered), approval, error, and report last
//   harness  every completion event, inference calls included (captureInferenceCalls)
//   model    every remote model request and answer (foundry/runner/openai-round.ts)
//   mcp      every HTTP exchange with the env's MCP server (foundry/runner/bridge.ts)
// The `report` line is how control learns what went wrong on our side; without it control labels the
// attempt INFRA. A line that cannot be written is an infra reason too: an attempt without its full
// record cannot be audited, so it is not usable as data.
//
// Guards (phase 2.4, foundry/runner/guards.ts), each an infra reason when it trips:
//   the env's tools must be exactly the task's               (the bridge, at setup)
//   the model is offered only those and tool_search           (before every remote request, in the
//                                                             model round port; on every
//                                                             inference-call event, which stops a
//                                                             local run)
//   a harness error is ours unless it is the model's doing   (budget reached, context overflow)

import { Harness, renderedTools } from '../../vendor/qvac-harness/index.ts'
import type { CompletionEvent, ModelRoundPort } from '../../vendor/qvac-harness/index.ts'
import type { Endpoint } from './bitdeer.ts'
import { createBridge, type BridgeReport } from './bridge.ts'
import { frozenClock, localIso, type FrozenClock } from './clock.ts'
import { openEventLog, type EventLog, type Source } from './events.ts'
import { harnessErrorReason, toolGuard } from './guards.ts'
import { openaiRound, type ModelReport, type RemoteRound } from './openai-round.ts'
import { SPEC_VERSION, type Spec } from './spec.ts'

export interface RunnerReport {
  readonly attemptId: string
  // every reason the attempt says nothing about the model, from the runner's side: its own failed
  // stages, then the bridge's and the model's infra reasons. Empty for a clean run.
  readonly infraReasons: string[]
  readonly toolCalls: number
  // which tool definitions the model saw; the definitions are in the `tools` line
  readonly toolsHash: string | null
  // the date the user turn was stamped with
  readonly clock: { readonly today: string; readonly stampedAt: string } | null
  readonly startedAt: string
  readonly durationMs: number
  readonly bridge: Omit<BridgeReport, 'tools'>
  readonly modelReport: ModelReport | null
}

export interface AttemptOptions {
  // the attempt's events.jsonl
  readonly logFile: URL | string
  // where a remote model is reached; the runner passes Bitdeer's, a test its fake
  readonly endpoint: () => Endpoint
  // the model's turns as they arrive, for whoever watches; nothing when absent
  readonly show?: (event: CompletionEvent) => void
  readonly say?: (line: string) => void
  // the harness to run; a test passes a fake that emits chosen events
  readonly harness?: () => HarnessLike
}

export type HarnessLike = Pick<Harness, 'completion' | 'close'>

type ErrorEvent = Extract<CompletionEvent, { type: 'error' }>

export async function runAttempt(spec: Spec, options: AttemptOptions): Promise<RunnerReport> {
  const say = options.say ?? (() => {})
  const started = new Date()
  const errors: string[] = []
  const log = openEventLog(options.logFile, spec.log.nextSeq)
  const remote = spec.model.type === 'remote' ? spec.model.remote : null
  const model = spec.model.type === 'remote' ? spec.model.remote.student : spec.model.local.id

  // the first line that cannot be written is the reason; later ones would only repeat it
  let logFailure: string | null = null
  function record(source: Source, kind: string, data: unknown): void {
    try {
      log.append(source, kind, data)
    } catch (err) {
      logFailure ??= `event log: ${err instanceof Error ? err.message : String(err)}`
    }
  }

  function recordHarness(event: CompletionEvent): void {
    try {
      log.harness(event)
    } catch (err) {
      logFailure ??= `event log: ${err instanceof Error ? err.message : String(err)}`
    }
  }

  // A tripped tool guard: recorded once, and an infra reason. The run is then stopped by whoever
  // tripped it (the port throws, the event loop breaks).
  const refusals = new Set<string>()
  function refuse(reason: string): void {
    if (refusals.has(reason)) return
    refusals.add(reason)
    errors.push(reason)
    record('runner', 'error', { stage: 'tool allowlist', message: reason })
  }

  const checkTools = toolGuard(spec.tools)

  // The model round port, checking what the model is about to be offered before anything is sent.
  function guarded(port: ModelRoundPort): ModelRoundPort {
    return async (request, io) => {
      const offered = renderedTools(request.tools, request.toolHistory ?? request.history) ?? []
      const refused = checkTools(
        offered.map((tool) => tool.name),
        `round ${request.round}`
      )
      if (refused) {
        refuse(refused)
        throw new Error(refused)
      }
      return port(request, io)
    }
  }

  // Runs one stage; a failure is recorded as an infra reason and stops the attempt.
  async function step<T>(name: string, run: () => Promise<T>): Promise<T | undefined> {
    try {
      return (await run()) ?? (true as T)
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err)
      errors.push(`${name} failed: ${message}`)
      record('runner', 'error', { stage: name, message })
      return undefined
    }
  }

  record('runner', 'start', {
    spec: SPEC_VERSION,
    attemptId: spec.attemptId,
    node: process.version,
    platform: process.platform,
    arch: process.arch
  })

  // a sink's own throw is caught by the bridge and the model round and reported as an infra reason
  const bridge = createBridge({
    name: spec.mcp.name,
    url: spec.mcp.url,
    // the env must list exactly the task's tools, by name
    expectedTools: spec.tools,
    defer: spec.run.defer,
    wire: {
      attempt: spec.attemptId,
      write: ({ v: _v, attempt: _attempt, ...line }) => log.append('mcp', 'exchange', line)
    }
  })
  let rounds: RemoteRound | undefined
  let clock: FrozenClock | undefined
  let toolCalls = 0
  const harnessErrors: ErrorEvent[] = []

  try {
    clock = await step('clock', async () => frozenClock(spec.today, spec.time))
    rounds = remote
      ? await step('model setup', async () =>
          openaiRound(remote, {
            endpoint: options.endpoint(),
            log: {
              attempt: spec.attemptId,
              write: ({ v: _v, attempt: _attempt, ...line }) => log.append('model', 'request', line)
            }
          })
        )
      : undefined
    const ready = clock !== undefined && (!remote || rounds !== undefined)
    const tools = ready ? await step('bridge setup', () => bridge.tools()) : undefined
    const offered = bridge.report().tools
    if (offered) record('runner', 'tools', offered)
    if (clock && tools) {
      say(`today: ${clock.today} (the world's), stamped ${localIso(clock.at)}`)
      say(`tools: ${tools.map((t) => `${t.name}${t.defer ? ' (deferred)' : ''}`).join(', ')}\n`)
      const { now } = clock
      const harness = options.harness?.() ?? new Harness()
      await step('run', async () => {
        try {
          for await (const event of harness.completion({
            model,
            messages: [{ role: 'user', content: spec.prompt }],
            tools,
            // the world's date, not the machine's
            now,
            maxToolRounds: spec.run.maxToolRounds,
            // each round's request as the harness builds it, system prompt included, local or remote
            captureInferenceCalls: true,
            // the remote model summarises at the student's window (harness ADR 2026-12-05)
            ...(remote &&
              rounds && {
                agent: { ctxSize: remote.ctxSize },
                modelRound: guarded(rounds.port),
                modelRoundSummary: rounds.summary
              }),
            // every MCP tool is a write that asks; here the runner allows and records it
            approve: async (call) => {
              say(`  [approve] ${call.name} ${JSON.stringify(call.arguments)} -> yes`)
              record('runner', 'approval', { call, decision: true, by: 'runner-auto' })
              return true
            }
          })) {
            if (event.type === 'tool-call') toolCalls++
            if (event.type === 'error') harnessErrors.push(event)
            recordHarness(event)
            options.show?.(event)
            // the tools of this request, as the harness rendered them; leaving the loop aborts the run
            if (event.type === 'inference-call') {
              const refused = checkTools(
                (event.call.tools ?? []).map((tool) => tool.name),
                `round ${event.call.round}`
              )
              if (refused) {
                refuse(refused)
                break
              }
            }
          }
        } finally {
          await harness.close()
        }
      })
    }
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err)
    errors.push(`runner crashed: ${message}`)
    record('runner', 'error', { stage: 'crash', message })
  }

  try {
    log.flush()
  } catch (err) {
    logFailure ??= `event log: ${err instanceof Error ? err.message : String(err)}`
  }

  const { tools: offeredTools, ...bridgeReport } = bridge.report()
  const modelReport = rounds?.report() ?? null
  // a tripped guard's own throw comes back as an error event; its reason is already in `errors`
  const errorReasons = harnessErrors
    .filter((event) => !refusals.has(event.message))
    .map((event) => harnessErrorReason(event, { budgetHit: modelReport?.budgetHit ?? null }))
    .filter((reason): reason is string => reason !== null)
  const report: RunnerReport = {
    attemptId: spec.attemptId,
    infraReasons: [
      ...errors,
      ...bridgeReport.infra.reasons,
      ...(modelReport?.infra.reasons ?? []),
      ...errorReasons,
      ...(logFailure ? [logFailure] : [])
    ],
    toolCalls,
    toolsHash: offeredTools?.hash ?? null,
    clock: clock ? { today: clock.today, stampedAt: localIso(clock.at) } : null,
    startedAt: started.toISOString(),
    durationMs: Date.now() - started.getTime(),
    bridge: bridgeReport,
    modelReport
  }
  // last: if it cannot be written, control finds no report and labels the attempt INFRA
  log.append('runner', 'report', report)
  return report
}
