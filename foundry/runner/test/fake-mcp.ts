// A scriptable MCP server for bridge tests: the same session protocol as the env's Python
// server (400 without a session, mcp-session-id on initialize, SSE answers to tools/call).

import http from 'node:http'
import type { AddressInfo } from 'node:net'

export type Reply =
  | { readonly text: string }
  | { readonly error: string; readonly meta?: Record<string, unknown> }
  | { readonly httpStatus: number; readonly body?: string }
  | { readonly rpcError: string }
  | { readonly drop: true }
  | { readonly delayMs: number; readonly then: Reply }

export interface FakeOptions {
  readonly tools?: readonly string[]
  // per tool name; default `The <name> tool.`
  readonly descriptions?: Record<string, string>
  // raw entries appended to the listing as they are, e.g. one the harness cannot read
  readonly extraListed?: readonly unknown[]
  // per tool name; default `{ text: 'ok' }`
  readonly replies?: Record<string, (args: Record<string, unknown>) => Reply>
}

export interface Fake {
  readonly url: string
  // every request, in order: JSON-RPC method and the status the fake answered
  readonly log: { method: string; status: number }[]
  close(): Promise<void>
}

const DEFAULT_TOOLS = ['complete_task', 'list_tasks']

export async function startFake(options: FakeOptions = {}): Promise<Fake> {
  const tools = options.tools ?? DEFAULT_TOOLS
  const sessions = new Set<string>()
  const log: { method: string; status: number }[] = []
  let next = 1

  const server = http.createServer(async (req, res) => {
    const chunks: Buffer[] = []
    for await (const chunk of req) chunks.push(chunk as Buffer)
    const message = JSON.parse(Buffer.concat(chunks).toString('utf8'))
    const method: string = message.method
    const send = (status: number, body: string, headers: Record<string, string> = {}) => {
      log.push({ method, status })
      res.writeHead(status, headers).end(body)
    }
    const json = (result: unknown, headers: Record<string, string> = {}) =>
      send(200, JSON.stringify({ jsonrpc: '2.0', id: message.id, result }), {
        'content-type': 'application/json',
        ...headers
      })

    if (method === 'initialize') {
      const session = `s${next++}`
      sessions.add(session)
      return json(
        { protocolVersion: '2025-03-26', capabilities: { tools: {} }, serverInfo: { name: 'fake', version: '0' } },
        { 'mcp-session-id': session }
      )
    }

    if (method.startsWith('notifications/')) return send(202, '')

    if (!sessions.has(String(req.headers['mcp-session-id']))) {
      return send(
        400,
        JSON.stringify({ jsonrpc: '2.0', id: 'server-error', error: { code: -32600, message: 'Bad Request: Missing session ID' } }),
        { 'content-type': 'application/json' }
      )
    }

    if (method === 'tools/list') {
      return json({
        tools: [
          ...tools.map((name) => ({
            name,
            description: options.descriptions?.[name] ?? `The ${name} tool.`,
            inputSchema: { type: 'object', properties: { task_id: { type: 'integer' } }, required: ['task_id'] }
          })),
          ...(options.extraListed ?? [])
        ]
      })
    }

    const { name, arguments: args } = message.params
    const reply = options.replies?.[name]?.(args) ?? { text: 'ok' }
    respond(reply)

    function respond(reply: Reply): void {
      if ('delayMs' in reply) {
        setTimeout(() => respond(reply.then), reply.delayMs)
      } else if ('drop' in reply) {
        log.push({ method, status: 0 })
        req.socket.destroy()
      } else if ('httpStatus' in reply) {
        send(reply.httpStatus, reply.body ?? '', { 'content-type': 'text/plain' })
      } else {
        const envelope =
          'rpcError' in reply
            ? { jsonrpc: '2.0', id: message.id, error: { code: -32603, message: reply.rpcError } }
            : {
                jsonrpc: '2.0',
                id: message.id,
                result:
                  'text' in reply
                    ? { content: [{ type: 'text', text: reply.text }], isError: false }
                    : { content: [{ type: 'text', text: reply.error }], isError: true, ...(reply.meta ? { _meta: reply.meta } : {}) }
              }
        send(200, `event: message\ndata: ${JSON.stringify(envelope)}\n\n`, { 'content-type': 'text/event-stream' })
      }
    }
  })

  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve))
  const { port } = server.address() as AddressInfo

  return {
    url: `http://127.0.0.1:${port}/mcp`,
    log,
    close: () =>
      new Promise<void>((resolve) => {
        server.closeAllConnections()
        server.close(() => resolve())
      })
  }
}
