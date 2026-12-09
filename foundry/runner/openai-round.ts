// The model side of a run on a remote OpenAI-compatible model (docs/03, Phase 1.5).
//
// The harness hands each generating and wrap-up round to its `modelRound` port; this port sends
// it to the provider and streams the answer back. Everything else (tools, approvals, tool_search,
// nudges) stays in the harness. A round arrives whole: the harness keeps the conversation and
// resends it every round; the provider keeps nothing between requests.
//
// Token counts come back as the round's stats, so the harness can tell how full the window is:
// cacheTokens = prompt + output − thinking, the size the next request carries before the new
// tool result. Never estimated from characters (harness rule).
//
// Every request is logged as one line (a `model` line of the attempt's event log), and every failure
// to get an answer is an infra reason: the attempt then says nothing about the model.

import { renderedTools } from '../../vendor/qvac-harness/index.ts'
import type { ModelRoundIo, ModelRoundPort, ModelRoundRequest, ModelRoundResult } from '../../vendor/qvac-harness/index.ts'
import type { RemoteModel } from './models.ts'

type HarnessMessage = ModelRoundRequest['history'][number]
type SdkTool = NonNullable<ModelRoundRequest['tools']>[number]
type Final = ModelRoundResult['final']
type GenerationParams = NonNullable<ModelRoundRequest['generationParams']>

export const MODEL_LOG_VERSION = 1
export const BITDEER_HOST = 'api-inference.bitdeer.ai'

export interface Endpoint {
  readonly baseUrl: string
  readonly apiKey: string
}

// The only way the real key leaves SIMS: refused for any host but Bitdeer's (model-access skill).
export function bitdeerEndpoint(env: Readonly<Record<string, string | undefined>>): Endpoint {
  const apiKey = env.BITDEER_API_KEY?.trim()
  if (!apiKey) throw new Error('BITDEER_API_KEY is not set in SIMS/.env')
  const baseUrl = (env.BITDEER_BASE_URL || `https://${BITDEER_HOST}/v1`).replace(/\/+$/, '')
  const host = new URL(baseUrl).hostname
  if (host !== BITDEER_HOST) {
    throw new Error(`refusing to send the Bitdeer key to ${host}; only ${BITDEER_HOST} is allowed`)
  }

  return { baseUrl, apiKey }
}

export interface Usage {
  readonly prompt: number
  readonly completion: number
  readonly reasoning: number
  readonly cached: number
}

export interface ModelLine {
  readonly v: number
  readonly attempt: string
  readonly seq: number
  readonly round: number | null
  readonly kind: ModelRoundRequest['kind'] | 'summary'
  // 0 for the first send, then one per retry
  readonly try: number
  readonly startedAt: string
  readonly ms: number
  // the body as sent; the key is only ever in a header, which is not logged
  readonly request: unknown
  readonly response: {
    readonly status: number
    readonly content: string
    readonly thinking: string
    readonly toolCalls: { id: string; name: string; arguments: string }[]
    readonly finishReason: string | null
    readonly usage: Usage | null
  } | null
  readonly error: string | null
}

export interface ModelReport {
  readonly model: string
  readonly remoteId: string
  readonly ctxSize: number
  readonly requests: number
  readonly usage: Usage
  // set when the per-attempt budget stopped the run: the model's doing, not infra
  readonly budgetHit: string | null
  readonly infra: { readonly ok: boolean; readonly reasons: string[] }
}

export interface RemoteRound {
  readonly port: ModelRoundPort
  // one tool-less request for the harness's fold summary; null when it could not be had
  summary(prompt: string, signal?: AbortSignalLike): Promise<string | null>
  report(): ModelReport
}

export interface RemoteRoundOptions {
  readonly endpoint: Endpoint
  readonly log?: { readonly attempt: string; write(line: ModelLine): void } | undefined
  readonly retries?: number
  readonly backoffMs?: number
  readonly timeoutMs?: number
}

interface AbortSignalLike {
  readonly aborted: boolean
  addEventListener(type: 'abort', listener: () => void, options?: { once?: boolean }): void
  removeEventListener(type: 'abort', listener: () => void): void
}

export class BudgetExceeded extends Error {}

class Abandoned extends Error {}

// The model's own doing (a malformed answer is the harness's to judge); everything else is ours.
class SendFailure extends Error {
  readonly retryable: boolean
  constructor(message: string, retryable: boolean) {
    super(message)
    this.retryable = retryable
  }
}

interface Streamed {
  status: number
  content: string
  thinking: string
  calls: { id: string; name: string; arguments: string }[]
  finishReason: string | null
  usage: Usage | null
}

const ZERO: Usage = { prompt: 0, completion: 0, reasoning: 0, cached: 0 }

export function openaiRound(model: RemoteModel, options: RemoteRoundOptions): RemoteRound {
  const { endpoint, log, retries = 2, backoffMs = 1_000, timeoutMs = 300_000 } = options
  const reasons: string[] = []
  let requests = 0
  let seq = 0
  let usage = ZERO
  let budgetHit: string | null = null

  // One logical request: sent, retried on 429/5xx/network, logged per send, counted once.
  async function exchange(
    body: Record<string, unknown>,
    meta: { round: number | null; kind: ModelLine['kind'] },
    signal: AbortSignalLike | undefined,
    onSend: (attempt: number) => ((delta: { content?: string; thinking?: string }) => void) | undefined
  ): Promise<Streamed> {
    const spent = usage.prompt + usage.completion
    if (requests >= model.budget.requests || spent >= model.budget.tokens) {
      budgetHit ??= `budget reached: ${requests} requests, ${spent} tokens (limits ${model.budget.requests}, ${model.budget.tokens})`
      throw new BudgetExceeded(budgetHit)
    }

    requests++
    for (let attempt = 0; ; attempt++) {
      const startedAt = new Date()
      let streamed: Streamed | null = null
      let error: SendFailure | Abandoned | null = null
      try {
        streamed = await send(endpoint, body, { signal, timeoutMs, onDelta: onSend(attempt) })
        return streamed
      } catch (err) {
        error = err instanceof SendFailure || err instanceof Abandoned ? err : new SendFailure(String(err), false)
        if (error instanceof Abandoned) throw error
        if (!error.retryable || attempt >= retries) {
          reasons.push(`model ${meta.kind} request${meta.round === null ? '' : ` (round ${meta.round})`}: ${error.message}`)
          throw error
        }
      } finally {
        if (streamed?.usage) usage = add(usage, streamed.usage)
        write({
          v: MODEL_LOG_VERSION,
          attempt: log?.attempt ?? '',
          seq: seq++,
          round: meta.round,
          kind: meta.kind,
          try: attempt,
          startedAt: startedAt.toISOString(),
          ms: Date.now() - startedAt.getTime(),
          request: body,
          response: streamed && {
            status: streamed.status,
            content: streamed.content,
            thinking: streamed.thinking,
            toolCalls: streamed.calls,
            finishReason: streamed.finishReason,
            usage: streamed.usage
          },
          error: error?.message ?? null
        })
      }

      await sleep(backoffMs * 2 ** attempt, signal)
    }
  }

  function write(line: ModelLine): void {
    if (!log) return
    try {
      log.write(line)
    } catch (err) {
      reasons.push(`model log: ${err instanceof Error ? err.message : String(err)}`)
    }
  }

  const port: ModelRoundPort = async (request, io) => {
    const history = request.toolHistory ?? request.history
    const tools = renderedTools(request.tools, history)?.map(openaiTool)
    const body = {
      model: model.remoteId,
      messages: history.map(openaiMessage),
      ...(tools?.length ? { tools } : {}),
      ...openaiParams(request.generationParams, model, Boolean(tools?.length)),
      stream: true
    }
    const answer = await exchange(body, { round: request.round, kind: request.kind }, io.signal, (attempt) =>
      emitter(io, attempt)
    )

    return { contentText: answer.content, final: final(answer), ctxSize: model.ctxSize }
  }

  return {
    port,
    async summary(prompt, signal) {
      const body = {
        model: model.remoteId,
        messages: [{ role: 'user', content: prompt }],
        ...(model.noThinking ?? {}),
        stream: true
      }
      try {
        const answer = await exchange(body, { round: null, kind: 'summary' }, signal, () => undefined)
        return answer.content.trim() || null
      } catch {
        return null
      }
    },
    report() {
      return {
        model: model.name,
        remoteId: model.remoteId,
        ctxSize: model.ctxSize,
        requests,
        usage,
        budgetHit,
        infra: { ok: reasons.length === 0, reasons: [...reasons] }
      }
    }
  }
}

// --- request mapping ------------------------------------------------------------------------

// The harness's structured history (toolHistory): calls and results carry their ids.
export function openaiMessage(message: HarnessMessage): Record<string, unknown> {
  if (message.role === 'assistant' && message.toolCalls?.length) {
    return {
      role: 'assistant',
      content: message.content || null,
      tool_calls: message.toolCalls.map((call) => ({
        id: call.id,
        type: 'function',
        function: { name: call.name, arguments: JSON.stringify(call.arguments) }
      }))
    }
  }

  if (message.role === 'tool') {
    // a tool turn the harness wrote without a call (a skill or direct load) answers no tool_call
    return message.toolCallId
      ? { role: 'tool', tool_call_id: message.toolCallId, content: message.content }
      : { role: 'user', content: message.content }
  }

  return { role: message.role, content: message.content }
}

export function openaiTool({ name, description, parameters }: SdkTool): Record<string, unknown> {
  return { type: 'function', function: { name, description, parameters } }
}

// The student's sampler, in OpenAI's names. top_k and repeat_penalty have no standard name: dropped.
export function openaiParams(
  params: GenerationParams | undefined,
  model: RemoteModel,
  hasTools: boolean
): Record<string, unknown> {
  const p = params ?? {}
  const off = p.reasoning_budget === 0 && model.noThinking
  const out: Record<string, unknown> = {
    ...(p.temp !== undefined && { temperature: p.temp }),
    ...(p.top_p !== undefined && { top_p: p.top_p }),
    ...(p.presence_penalty !== undefined && { presence_penalty: p.presence_penalty }),
    ...(p.frequency_penalty !== undefined && { frequency_penalty: p.frequency_penalty }),
    ...(p.seed !== undefined && { seed: p.seed }),
    ...(p.predict !== undefined && { max_tokens: p.predict + (off ? 0 : model.thinkingRoom) }),
    ...(hasTools && p.tool_choice !== undefined && { tool_choice: p.tool_choice }),
    ...(hasTools && p.parallel_tool_calls !== undefined && { parallel_tool_calls: p.parallel_tool_calls }),
    ...(off ? model.noThinking : {})
  }

  return out
}

// --- the answer -----------------------------------------------------------------------------

function emitter(io: ModelRoundIo, attempt: number): (delta: { content?: string; thinking?: string }) => void {
  // a retry restarts the round, so what the failed send streamed is replaced
  let emit = attempt === 0 ? io.emit : null
  return (delta) => {
    emit ??= io.retake()
    if (delta.thinking) emit({ type: 'thinking', text: delta.thinking })
    if (delta.content) emit({ type: 'content', text: delta.content })
  }
}

function final(answer: Streamed): Final {
  const toolCalls: Final['toolCalls'] = []
  const toolErrors: NonNullable<Final['toolErrors']> = []
  for (const [index, call] of answer.calls.entries()) {
    call.id ||= `call_${index}`
    try {
      const args: unknown = JSON.parse(call.arguments || '{}')
      if (!args || typeof args !== 'object' || Array.isArray(args)) throw new Error('arguments are not an object')
      toolCalls.push({ id: call.id, name: call.name, arguments: args as Record<string, unknown> })
    } catch (err) {
      toolErrors.push({
        code: 'PARSE_ERROR',
        message: `${call.name}: ${err instanceof Error ? err.message : String(err)}`,
        raw: call.arguments
      })
    }
  }

  const result: Final = {
    contentText: answer.content,
    toolCalls,
    raw: { fullText: answer.content },
    stopReason: answer.finishReason === 'length' ? 'length' : 'eos'
  }
  if (answer.thinking) result.thinkingText = answer.thinking
  if (toolErrors.length) result.toolErrors = toolErrors
  if (answer.usage) {
    const output = answer.usage.completion - answer.usage.reasoning
    result.stats = { promptTokens: answer.usage.prompt, generatedTokens: output, cacheTokens: answer.usage.prompt + output }
  }

  return result
}

// --- the wire -------------------------------------------------------------------------------

async function send(
  endpoint: Endpoint,
  body: Record<string, unknown>,
  { signal, timeoutMs, onDelta }: {
    signal: AbortSignalLike | undefined
    timeoutMs: number
    onDelta: ((delta: { content?: string; thinking?: string }) => void) | undefined
  }
): Promise<Streamed> {
  if (signal?.aborted) throw new Abandoned('aborted')
  const controller = new AbortController()
  let timedOut = false
  const abort = () => controller.abort()
  const timer = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, timeoutMs)
  signal?.addEventListener('abort', abort, { once: true })
  try {
    const response = await fetch(`${endpoint.baseUrl}/chat/completions`, {
      method: 'POST',
      headers: { authorization: `Bearer ${endpoint.apiKey}`, 'content-type': 'application/json' },
      body: JSON.stringify(body),
      redirect: 'error',
      signal: controller.signal
    })
    if (!response.ok) {
      const text = (await response.text()).slice(0, 500)
      throw new SendFailure(`HTTP ${response.status}: ${text}`, response.status === 429 || response.status >= 500)
    }

    return await readStream(response, onDelta)
  } catch (err) {
    if (signal?.aborted) throw new Abandoned('aborted')
    if (timedOut) throw new SendFailure(`no answer within ${timeoutMs} ms`, true)
    if (err instanceof SendFailure) throw err
    // fetch failed, or the stream broke off: the network's doing
    const cause = err instanceof Error && err.cause instanceof Error ? ` (${err.cause.message})` : ''
    throw new SendFailure(`${err instanceof Error ? err.message : String(err)}${cause}`, true)
  } finally {
    clearTimeout(timer)
    signal?.removeEventListener('abort', abort)
  }
}

interface Chunk {
  choices?: {
    delta?: {
      content?: string | null
      reasoning_content?: string | null
      tool_calls?: { index?: number; id?: string; function?: { name?: string; arguments?: string } }[]
    }
    finish_reason?: string | null
  }[]
  usage?: {
    prompt_tokens?: number
    completion_tokens?: number
    reasoning_tokens?: number
    completion_tokens_details?: { reasoning_tokens?: number }
    prompt_tokens_details?: { cached_tokens?: number }
  } | null
}

async function readStream(
  response: Response,
  onDelta: ((delta: { content?: string; thinking?: string }) => void) | undefined
): Promise<Streamed> {
  const out: Streamed = { status: response.status, content: '', thinking: '', calls: [], finishReason: null, usage: null }
  let chunks = 0
  let buffer = ''
  const decoder = new TextDecoder()
  for await (const bytes of response.body ?? []) {
    buffer += decoder.decode(bytes as Uint8Array, { stream: true })
    let newline: number
    while ((newline = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, newline).trim()
      buffer = buffer.slice(newline + 1)
      if (!line.startsWith('data:')) continue
      const data = line.slice(5).trim()
      if (data === '[DONE]') continue
      let chunk: Chunk
      try {
        chunk = JSON.parse(data) as Chunk
      } catch {
        throw new SendFailure(`unreadable stream chunk: ${data.slice(0, 200)}`, false)
      }

      chunks++
      take(out, chunk, onDelta)
    }
  }

  if (chunks === 0) throw new SendFailure('the answer carried no chunks', true)
  return out
}

function take(
  out: Streamed,
  chunk: Chunk,
  onDelta: ((delta: { content?: string; thinking?: string }) => void) | undefined
): void {
  const u = chunk.usage
  if (u) {
    out.usage = {
      prompt: u.prompt_tokens ?? 0,
      completion: u.completion_tokens ?? 0,
      reasoning: u.completion_tokens_details?.reasoning_tokens ?? u.reasoning_tokens ?? 0,
      cached: u.prompt_tokens_details?.cached_tokens ?? 0
    }
  }

  for (const choice of chunk.choices ?? []) {
    const delta = choice.delta ?? {}
    const content = delta.content ?? ''
    const thinking = delta.reasoning_content ?? ''
    out.content += content
    out.thinking += thinking
    if (content || thinking) onDelta?.({ content, thinking })
    for (const piece of delta.tool_calls ?? []) {
      // the id and name come in the first piece of a call; its arguments arrive in fragments
      const index = piece.index ?? out.calls.length
      const call = (out.calls[index] ??= { id: '', name: '', arguments: '' })
      if (piece.id) call.id = piece.id
      if (piece.function?.name) call.name += piece.function.name
      if (piece.function?.arguments) call.arguments += piece.function.arguments
    }

    if (choice.finish_reason) out.finishReason = choice.finish_reason
  }
}

function add(a: Usage, b: Usage): Usage {
  return {
    prompt: a.prompt + b.prompt,
    completion: a.completion + b.completion,
    reasoning: a.reasoning + b.reasoning,
    cached: a.cached + b.cached
  }
}

function sleep(ms: number, signal: AbortSignalLike | undefined): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(new Abandoned('aborted'))
    const done = () => {
      clearTimeout(timer)
      reject(new Abandoned('aborted'))
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', done)
      resolve()
    }, ms)
    signal?.addEventListener('abort', done, { once: true })
  })
}
