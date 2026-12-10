// The runner-side MCP bridge (docs/03 decision of 2026-12-03).
//
// qvac-harness refuses MCP servers on localhost or private addresses, so McpPlugin cannot
// reach a Docker env. We build the tools with McpPlugin's OWN code (listServerTools +
// serverTool), so the model sees exactly what it would see in deployment, and swap only the
// transport: each call goes through a fetch that reaches this one fixed URL and nothing else.
//
// Labels: the bridge also records every call and classifies it, so an attempt where our env
// failed is labelled INFRA instead of being counted as the model's failure. What the model
// receives is never changed.
//
// Wire log: every HTTP exchange (setup and tool calls) is also handed to an optional wire sink as one
// line: request and response bodies (capped), session ids, times. The runner writes them into the
// attempt's event log as `mcp` lines (foundry/runner/attempt.ts); `seq` joins a line to its Exchange in
// the runner's report.
//
// Tool definitions: the report also keeps the tool definitions the model was given, as the harness renders
// them (toSdkTool), with the server's own listing and a hash, so every attempt can later be turned
// into a training example with the definitions it really ran with.
//
// The allowlist: an env lists all its tools, and a task allows some of them (task.yaml). The bridge hands
// the harness only the allowed ones, so the model is never offered the others and they are not in the
// hash. A tool the task allows but the env doesn't list is the env's failure: setup fails (INFRA).

import { createHash } from 'node:crypto'
import { toSdkTool } from '../../vendor/qvac-harness/index.ts'
import type { ToolDefinition, ToolExecuteContext, ToolFetch, ToolFetchInit } from '../../vendor/qvac-harness/index.ts'
// Internal to the harness (not its public API): re-check on every pin bump (run one attempt, compare toolsHash).
import { listServerTools, serverTool } from '../../vendor/qvac-harness/plugins/mcp/server.ts'
import type { McpServerConfig } from '../../vendor/qvac-harness/plugins/mcp/server.ts'

// The env's own failures carry this in the tool result's _meta (envs/*/mcp/server.py).
export const INFRA_META = 'sims/infra'

// The harness's own per-request timeout (plugins/mcp/protocol.ts TIMEOUT_MS).
const REQUEST_TIMEOUT_MS = 30_000
const SETUP_TIMEOUT_MS = 10_000
const NULL_BODY_STATUS = new Set([101, 204, 205, 304])

export const WIRE_VERSION = 1
const WIRE_BODY_LIMIT = 64 * 1024
// the only headers worth keeping: what the MCP session protocol uses
const WIRE_HEADERS = ['content-type', 'accept', 'mcp-session-id', 'mcp-protocol-version']
// never written, even though no credentials pass through the bridge today
const SECRET_HEADERS = new Set(['authorization', 'proxy-authorization', 'cookie', 'set-cookie'])

export interface WireBody {
  readonly body: string
  // the full size in UTF-8 bytes, before any cut
  readonly bytes: number
  readonly truncated: boolean
}

export interface WireLine {
  readonly v: typeof WIRE_VERSION
  readonly attempt: string
  readonly seq: number
  readonly phase: 'setup' | 'call'
  readonly callId: string | null
  readonly tool: string | null
  readonly method: string
  readonly startedAt: string
  readonly endedAt: string
  readonly ms: number
  readonly request: WireBody & { readonly headers: Record<string, string> }
  // null when no answer arrived (transport error, timeout)
  readonly response: (WireBody & { readonly status: number; readonly headers: Record<string, string> }) | null
  readonly error: string | null
}

export interface WireSink {
  readonly attempt: string
  // called as each exchange finishes; a throw is recorded as an infra reason, never passed on
  write(line: WireLine): void
}

export interface BridgeOptions {
  // `<name>__<tool>` names the tools, as McpPlugin does
  readonly name: string
  // the env's MCP endpoint: the only URL the bridge will reach
  readonly url: string
  // the task's allowlist, by the names the model sees (`<name>__<tool>`): the env must list every one,
  // and its other tools are dropped, never offered
  readonly expectedTools: readonly string[]
  // McpPlugin's default is deferred: tool names first, schemas through tool_search
  readonly defer?: boolean
  readonly timeoutMs?: number
  readonly setupTimeoutMs?: number
  // where each exchange's wire line goes (the event log); no record when absent
  readonly wire?: WireSink
  // bodies longer than this many UTF-8 bytes are cut in the wire line, never in what the model sees
  readonly wireBodyLimit?: number
}

export interface Exchange {
  // the exchange's wire line has the same seq
  readonly seq: number
  readonly method: string
  status?: number
  ms: number
  error?: string
}

export type CallOutcome = 'ok' | 'tool_error' | 'infra'

export interface InfraFinding {
  // env: the MCP server marked it; bridge: the transport or protocol failed
  readonly source: 'env' | 'bridge'
  readonly kind: string
  readonly detail: string
}

export interface CallRecord {
  readonly callId: string | undefined
  readonly tool: string
  readonly startedAt: string
  ms: number
  readonly exchanges: Exchange[]
  outcome: CallOutcome
  infra?: InfraFinding
}

// A tool exactly as the harness hands it to the model.
export type RenderedTool = ReturnType<typeof toSdkTool>

export interface ToolsRecord {
  // `sha256:<hex>` of the rendered list, keys sorted: equal hashes mean the model saw the same tools
  readonly hash: string
  // what the model was given: McpPlugin's shaping, then the harness's rendering (intent field,
  // flattened properties, deferLoading)
  readonly rendered: RenderedTool[]
  // the server's tools/list entries, as sent
  readonly server: unknown[]
}

export interface BridgeReport {
  readonly setup: Exchange[]
  readonly calls: CallRecord[]
  // null until tools() has succeeded
  readonly tools: ToolsRecord | null
  readonly infra: { readonly ok: boolean; readonly reasons: string[] }
}

export interface Bridge {
  tools(): Promise<ToolDefinition[]>
  report(): BridgeReport
}

export class BridgeSetupError extends Error {
  override name = 'BridgeSetupError'
}

// What the last successful tools/call response said, beyond what the harness passes on.
interface Seen {
  envInfra?: { kind: string; detail: string }
  rpcError?: string
}

export function createBridge(options: BridgeOptions): Bridge {
  const pinned = new URL(options.url).href
  const timeoutMs = options.timeoutMs ?? REQUEST_TIMEOUT_MS
  const server: McpServerConfig =
    options.defer === false
      ? { name: options.name, url: options.url, defer: false }
      : { name: options.name, url: options.url }
  const setup: Exchange[] = []
  const calls: CallRecord[] = []
  const wireLimit = options.wireBodyLimit ?? WIRE_BODY_LIMIT
  const wireFailures: string[] = []
  let seq = 0
  // filled from the setup's tools/list answers (every page)
  let serverTools: unknown[] = []
  let toolsRecord: ToolsRecord | null = null

  function writeLine(line: WireLine): void {
    try {
      options.wire?.write(line)
    } catch (err) {
      const reason = `bridge wire: ${err instanceof Error ? err.message : String(err)}`
      if (!wireFailures.includes(reason)) wireFailures.push(reason)
    }
  }

  // A fetch that reaches only the env's MCP endpoint, in place of the harness's guarded fetch.
  // Like the guarded fetch, it reads the whole body before resolving.
  // `call` is absent during setup (listing the tools).
  function fetchFor(exchanges: Exchange[], call?: CallRecord, seen?: Seen): ToolFetch {
    return (async (input: string | URL, init: ToolFetchInit = {}) => {
      const url = new URL(String(input))
      if (url.href !== pinned) {
        throw new Error(`bridge refuses ${url.href}: only ${pinned} is allowed`)
      }

      const requestText = bodyText(init.body)
      const method = rpcMethod(requestText)
      const exchange: Exchange = { seq: ++seq, method, ms: 0 }
      exchanges.push(exchange)
      const started = Date.now()
      let answer: { status: number; headers: Headers; text: string } | undefined
      // the harness passes Bare's AbortSignal; Node's fetch wants its own
      const controller = new AbortController()
      const outer = init.signal as { aborted?: boolean; addEventListener?: Function; removeEventListener?: Function } | undefined
      const onAbort = () => controller.abort()
      if (outer?.aborted) controller.abort()
      outer?.addEventListener?.('abort', onAbort)
      const timer = setTimeout(() => controller.abort(), timeoutMs)
      try {
        const response = await fetch(url, { ...init, signal: controller.signal } as RequestInit)
        const text = await response.text()
        exchange.status = response.status
        answer = { status: response.status, headers: response.headers, text }
        if (!call && method === 'tools/list') {
          serverTools.push(...listedEntries(response.status, response.headers.get('content-type') ?? '', text))
        }
        if (seen && method === 'tools/call') {
          readToolsCall(seen, response.status, response.headers.get('content-type') ?? '', text)
        }

        return new Response(NULL_BODY_STATUS.has(response.status) ? null : text, {
          status: response.status,
          statusText: response.statusText,
          headers: response.headers
        })
      } catch (err) {
        const error = err instanceof Error ? err : new Error(String(err))
        exchange.error = controller.signal.aborted ? 'timeout' : `${error.message}${causeOf(error)}`
        // sendMcp reports an AbortError as `request timed out`, as it does for its own timeout
        if (controller.signal.aborted && error.name !== 'AbortError') {
          throw Object.assign(new Error('request aborted'), { name: 'AbortError' })
        }
        throw error
      } finally {
        clearTimeout(timer)
        outer?.removeEventListener?.('abort', onAbort)
        const ended = Date.now()
        exchange.ms = ended - started
        if (options.wire) {
          writeLine({
            v: WIRE_VERSION,
            attempt: options.wire.attempt,
            seq: exchange.seq,
            phase: call ? 'call' : 'setup',
            callId: call?.callId ?? null,
            tool: call?.tool ?? null,
            method,
            startedAt: new Date(started).toISOString(),
            endedAt: new Date(ended).toISOString(),
            ms: exchange.ms,
            request: { headers: headerSubset(init.headers), ...capped(requestText, wireLimit) },
            response: answer
              ? { status: answer.status, headers: headerSubset(answer.headers), ...capped(answer.text, wireLimit) }
              : null,
            error: exchange.error ?? null
          })
        }
      }
    }) as never
  }

  function wrap(shaped: ToolDefinition): ToolDefinition {
    const { egress: _egress, ...rest } = shaped // the egress hook would refuse localhost
    return {
      ...rest,
      execute: async (args: Record<string, unknown>, ctx?: ToolExecuteContext) => {
        const call: CallRecord = {
          callId: ctx?.callId,
          tool: shaped.name,
          startedAt: new Date().toISOString(),
          ms: 0,
          exchanges: [],
          outcome: 'ok'
        }
        calls.push(call)
        const seen: Seen = {}
        const started = Date.now()
        try {
          const output = await shaped.execute(args, { ...ctx, fetch: fetchFor(call.exchanges, call, seen) })
          classify(call, output, seen)
          return output // untouched: the model sees what it would see in deployment
        } catch (err) {
          call.outcome = 'infra'
          call.infra = { source: 'bridge', kind: 'crash', detail: err instanceof Error ? err.message : String(err) }
          throw err
        } finally {
          call.ms = Date.now() - started
        }
      }
    } as ToolDefinition
  }

  return {
    async tools() {
      serverTools = []
      let listed
      try {
        listed = await listServerTools(server, {
          fetch: fetchFor(setup),
          credentialStore: undefined,
          timeoutMs: options.setupTimeoutMs ?? SETUP_TIMEOUT_MS
        })
      } catch (err) {
        throw new BridgeSetupError(`cannot list tools at ${pinned}: ${err instanceof Error ? err.message : String(err)}`)
      }

      // McpPlugin leaves out a tool whose listing it cannot read; the model would never see it
      const kept = new Set(listed.map((tool) => tool.name))
      const dropped = serverTools
        .map((entry, index) => (isObject(entry) && typeof entry.name === 'string' ? entry.name : `#${index + 1}`))
        .filter((name) => !kept.has(name))
      if (dropped.length) {
        throw new BridgeSetupError(`the harness dropped tools it could not read at ${pinned}: ${dropped.join(', ')}`)
      }

      const shaped = listed.map((tool) => serverTool(server, tool, undefined))
      // every tool the task allows must be there; a missing one is the env's failure, not the model's
      const names = new Set(shaped.map((tool) => tool.name))
      const expected = new Set(options.expectedTools)
      const missing = [...expected].filter((name) => !names.has(name))
      if (missing.length) {
        throw new BridgeSetupError(`the tools at ${pinned} lack the task's: missing ${missing.join(', ')}`)
      }
      // the env's other tools are not the task's: the model is never offered them
      const tools = shaped.filter((tool) => expected.has(tool.name)).map(wrap)

      const rendered = tools.map((tool) => toSdkTool(tool))
      toolsRecord = {
        hash: `sha256:${createHash('sha256').update(canonicalJson(rendered)).digest('hex')}`,
        rendered,
        server: serverTools
      }
      return tools
    },

    report() {
      const reasons = calls
        .filter((call) => call.outcome === 'infra')
        .map((call) => {
          const { source, kind, detail } = call.infra!
          return `${call.tool}${call.callId ? ` (${call.callId})` : ''}: ${source} ${kind}: ${detail}`
        })
      // without its wire record an attempt cannot be audited, so it is not usable as data
      reasons.push(...wireFailures)
      return { setup, calls, tools: toolsRecord, infra: { ok: reasons.length === 0, reasons } }
    }
  }
}

// From sendMcp's result (plugins/mcp/call.ts) plus what the response itself carried.
function classify(call: CallRecord, output: unknown, seen: Seen): void {
  const out = (output ?? {}) as { status?: unknown; error?: unknown; code?: unknown }
  const error = typeof out.error === 'string' ? out.error : undefined
  const status = typeof out.status === 'number' ? out.status : undefined
  const bridge = (kind: string, detail: string) => {
    call.outcome = 'infra'
    call.infra = { source: 'bridge', kind, detail }
  }

  if (seen.envInfra) {
    call.outcome = 'infra'
    call.infra = { source: 'env', ...seen.envInfra }
  } else if (out.code === 'transport' || out.code === 'timeout') {
    const failed = call.exchanges.findLast((exchange) => exchange.error)
    bridge(out.code, [error, failed && `${failed.method}: ${failed.error}`].filter(Boolean).join('; '))
  } else if (status !== undefined && (status < 200 || status >= 300)) {
    bridge('http_status', `HTTP ${status}${error ? `: ${error}` : ''}`)
  } else if (seen.rpcError !== undefined) {
    bridge('rpc_error', seen.rpcError)
  } else if (error !== undefined && status === undefined) {
    // no HTTP answer to read: a redirect, a failed session handshake
    bridge('protocol', error)
  } else if (error !== undefined) {
    call.outcome = 'tool_error' // the server's isError: the model's own mistake
  }
}

// Only a 2xx answer is the call's own; a 400 before the session exists is retried by sendMcp.
function readToolsCall(seen: Seen, status: number, contentType: string, text: string): void {
  delete seen.envInfra
  delete seen.rpcError
  if (status < 200 || status >= 300) return
  let message: unknown
  try {
    message = JSON.parse(payloadOf(text, contentType))
  } catch {
    return
  }

  const record = isObject(message) ? message : {}
  if (isObject(record.error)) {
    seen.rpcError = typeof record.error.message === 'string' ? record.error.message : JSON.stringify(record.error)
  }

  const meta = isObject(record.result) && isObject(record.result._meta) ? record.result._meta : {}
  const marker = meta[INFRA_META]
  if (isObject(marker)) {
    seen.envInfra = { kind: String(marker.kind ?? 'unknown'), detail: String(marker.detail ?? '') }
  }
}

// The tool entries of one tools/list page; nothing when the answer is not a readable 2xx.
function listedEntries(status: number, contentType: string, text: string): unknown[] {
  if (status < 200 || status >= 300) return []
  try {
    const message: unknown = JSON.parse(payloadOf(text, contentType))
    const result = isObject(message) && isObject(message.result) ? message.result : {}
    return Array.isArray(result.tools) ? result.tools : []
  } catch {
    return []
  }
}

// JSON with object keys sorted at every level, so equal content always hashes the same.
function canonicalJson(value: unknown): string {
  return JSON.stringify(value, (_key, inner: unknown) =>
    isObject(inner) ? Object.fromEntries(Object.entries(inner).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))) : inner
  )
}

// An SSE answer carries the message in its last `data:` event.
function payloadOf(text: string, contentType: string): string {
  if (!contentType.includes('text/event-stream')) return text
  const events = text.split(/\r?\n\r?\n/).reverse()
  for (const event of events) {
    const data = event
      .split(/\r?\n/)
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(line.startsWith('data: ') ? 6 : 5))
      .join('\n')
    if (data) return data
  }
  return text
}

function rpcMethod(body: string): string {
  try {
    const parsed = JSON.parse(body)
    return typeof parsed?.method === 'string' ? parsed.method : '?'
  } catch {
    return '?'
  }
}

function bodyText(body: ToolFetchInit['body']): string {
  if (body === undefined) return ''
  if (typeof body === 'string') return body
  return new TextDecoder().decode(body)
}

// The protocol headers worth keeping, lower-cased; secrets are written as [redacted].
// Takes a header record, a pair list or a fetch Headers object.
export function headerSubset(
  headers: Record<string, string> | Iterable<[string, string]> | undefined
): Record<string, string> {
  const kept: Record<string, string> = {}
  if (!headers) return kept
  const pairs = Symbol.iterator in Object(headers) ? (headers as Iterable<[string, string]>) : Object.entries(headers)
  for (const [name, value] of pairs) {
    const key = name.toLowerCase()
    if (SECRET_HEADERS.has(key)) kept[key] = '[redacted]'
    else if (WIRE_HEADERS.includes(key)) kept[key] = value
  }
  return kept
}

// Cuts a body to `limit` UTF-8 bytes, on a character boundary.
export function capped(text: string, limit: number): WireBody {
  const bytes = Buffer.byteLength(text, 'utf8')
  if (bytes <= limit) return { body: text, bytes, truncated: false }
  // stream: true holds back a character cut in half instead of writing U+FFFD
  const body = new TextDecoder().decode(Buffer.from(text, 'utf8').subarray(0, limit), { stream: true })
  return { body, bytes, truncated: true }
}

function causeOf(error: Error): string {
  const cause = (error as { cause?: { code?: string; message?: string } }).cause
  return cause ? ` (${cause.code ?? cause.message ?? 'unknown cause'})` : ''
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}
