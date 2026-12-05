// A scriptable OpenAI-compatible server for openai-round tests: each request takes the next
// scripted answer, streamed as server-sent events the way Bitdeer sends them.

import http from 'node:http'
import type { AddressInfo } from 'node:net'

export type Answer =
  | { readonly chunks: readonly unknown[] }
  | { readonly status: number; readonly body?: string }
  | { readonly drop: true }
  | { readonly stallMs: number }

export interface FakeOpenai {
  readonly url: string
  // every request, in order: the parsed body and its authorization header
  readonly requests: { body: Record<string, unknown>; authorization: string | undefined }[]
  close(): Promise<void>
}

export async function startFakeOpenai(script: readonly Answer[]): Promise<FakeOpenai> {
  const requests: FakeOpenai['requests'] = []
  const server = http.createServer(async (req, res) => {
    const parts: Buffer[] = []
    for await (const part of req) parts.push(part as Buffer)
    requests.push({ body: JSON.parse(Buffer.concat(parts).toString('utf8')), authorization: req.headers.authorization })
    const answer = script[requests.length - 1] ?? { status: 500, body: 'script ran out' }
    if ('drop' in answer) return req.socket.destroy()
    if ('stallMs' in answer) return void setTimeout(() => res.writeHead(200).end(), answer.stallMs)
    if ('status' in answer) return res.writeHead(answer.status, { 'content-type': 'application/json' }).end(answer.body ?? '{}')
    res.writeHead(200, { 'content-type': 'text/event-stream' })
    for (const chunk of answer.chunks) res.write(`data: ${JSON.stringify(chunk)}\n\n`)
    res.end('data: [DONE]\n\n')
  })
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve))
  const { port } = server.address() as AddressInfo

  return {
    url: `http://127.0.0.1:${port}/v1`,
    requests,
    close: () =>
      new Promise((resolve) => {
        server.closeAllConnections()
        server.close(() => resolve())
      })
  }
}

// One streamed answer: thinking, content in pieces, optional tool calls in fragments, then usage.
export interface AnswerSpec {
  readonly thinking?: string
  readonly content?: readonly string[]
  readonly calls?: readonly { id: string; name: string; args: readonly string[] }[]
  readonly finish?: string
  readonly usage?: unknown
}

export function answer({
  thinking = '',
  content = [],
  calls = [],
  finish = calls.length ? 'tool_calls' : 'stop',
  usage = { prompt_tokens: 100, completion_tokens: 30, completion_tokens_details: { reasoning_tokens: 10 } }
}: AnswerSpec = {}): { chunks: unknown[] } {
  const delta = (d: Record<string, unknown>) => ({ choices: [{ index: 0, delta: d, finish_reason: null }] })
  const chunks: unknown[] = [delta({ role: 'assistant', content: '' })]
  if (thinking) chunks.push(delta({ reasoning_content: thinking }))
  for (const text of content) chunks.push(delta({ content: text }))
  calls.forEach((call, index) => {
    chunks.push(delta({ tool_calls: [{ index, id: call.id, type: 'function', function: { name: call.name, arguments: '' } }] }))
    for (const args of call.args) chunks.push(delta({ tool_calls: [{ index, type: 'function', function: { arguments: args } }] }))
  })
  chunks.push({ choices: [{ index: 0, delta: {}, finish_reason: finish }], usage })
  return { chunks }
}
