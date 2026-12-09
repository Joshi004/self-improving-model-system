// The model proxy (phase 2.6): it holds the Bitdeer key, so the runner does not.
//
//   node foundry/runner/model-proxy.ts      (the `model-proxy` service in foundry/runner/compose.yaml)
//
// Foundry control starts one per attempt, next to a runner in a container, and removes it when the
// runner is done (src/foundry/container.py). The runner sends its model requests here without a key
// (spec.json's `modelUrl`); this adds the key and forwards them to Bitdeer, and nowhere else
// (foundry/runner/bitdeer.ts). So a command the model may one day run in the runner's container finds
// no key to read.
//
// What passes is unchanged: the request body as the runner sent it, and the answer streamed back
// piece by piece as it arrives, with Bitdeer's status, so the runner's retry rules and its event log
// see exactly what they would see talking to Bitdeer directly. The runner still logs every request
// and answer itself; this logs one line per request (method, path, status, time, bytes), never a
// body, never the key.
//
// Only POST /v1/chat/completions is forwarded, plus GET /health for Docker's healthcheck.

import http from 'node:http'
import type { AddressInfo } from 'node:net'
import { once } from 'node:events'
import { pathToFileURL } from 'node:url'
import { bitdeerEndpoint, BITDEER_HOST, type Endpoint } from './bitdeer.ts'

export const PROXY_PORT = 8080
export const CHAT_PATH = '/v1/chat/completions'
const HEALTH_PATH = '/health'
// a request body past this is refused: a whole conversation is far smaller
const MAX_BODY_BYTES = 16 * 1024 * 1024

export interface ProxyOptions {
  // where requests go, with the key to add: Bitdeer in the container, a fake server in tests
  readonly upstream: Endpoint & { readonly apiKey: string }
  readonly port?: number
  readonly host?: string
  readonly log?: (line: string) => void
}

export interface ModelProxy {
  // the base URL to give the runner, like Bitdeer's: .../v1
  readonly url: string
  close(): Promise<void>
}

export async function startProxy({ upstream, port = 0, host = '127.0.0.1', log = console.log }: ProxyOptions): Promise<ModelProxy> {
  const target = `${upstream.baseUrl.replace(/\/+$/, '')}/chat/completions`

  const server = http.createServer((req, res) => {
    const started = Date.now()
    let status = 0
    let bytes = 0
    res.on('close', () => {
      log(JSON.stringify({ t: new Date().toISOString(), method: req.method, path: req.url, status, ms: Date.now() - started, bytes }))
    })
    const reply = (code: number, text: string) => {
      status = code
      res.writeHead(code, { 'content-type': 'text/plain; charset=utf-8' }).end(text)
    }

    if (req.url === HEALTH_PATH) return req.method === 'GET' ? reply(200, 'ok') : reply(405, 'GET only')
    if (req.url !== CHAT_PATH) return reply(404, `model proxy: only ${CHAT_PATH} is forwarded`)
    if (req.method !== 'POST') return reply(405, 'POST only')

    forward(req, res, {
      target,
      apiKey: upstream.apiKey,
      reply,
      sent: (code) => (status = code),
      counted: (n) => (bytes += n)
    }).catch(() => res.destroy())
  })
  // a long answer streams for minutes: no idle cut-off from this side
  server.requestTimeout = 0
  server.timeout = 0

  server.listen(port, host)
  await once(server, 'listening')
  const { port: bound } = server.address() as AddressInfo

  return {
    url: `http://${host}:${bound}/v1`,
    close: () =>
      new Promise((resolve) => {
        server.closeAllConnections()
        server.close(() => resolve())
      })
  }
}

interface Forward {
  readonly target: string
  readonly apiKey: string
  readonly reply: (code: number, text: string) => void
  readonly sent: (code: number) => void
  readonly counted: (bytes: number) => void
}

async function forward(req: http.IncomingMessage, res: http.ServerResponse, f: Forward): Promise<void> {
  const parts: Buffer[] = []
  let size = 0
  for await (const part of req) {
    size += (part as Buffer).length
    if (size > MAX_BODY_BYTES) return f.reply(413, `model proxy: request body over ${MAX_BODY_BYTES} bytes`)
    parts.push(part as Buffer)
  }

  // the runner going away (its timeout, a stop) ends the request to Bitdeer too
  const controller = new AbortController()
  res.on('close', () => {
    if (!res.writableFinished) controller.abort()
  })

  let response: Response
  try {
    response = await fetch(f.target, {
      method: 'POST',
      // nothing the client sent is passed on but the body and its type; the key is ours alone
      headers: { authorization: `Bearer ${f.apiKey}`, 'content-type': req.headers['content-type'] ?? 'application/json' },
      body: Buffer.concat(parts),
      redirect: 'error',
      signal: controller.signal
    })
  } catch (err) {
    if (controller.signal.aborted) return
    const cause = err instanceof Error && err.cause instanceof Error ? ` (${err.cause.message})` : ''
    return f.reply(502, `model proxy: no answer from upstream: ${err instanceof Error ? err.message : String(err)}${cause}`)
  }

  f.sent(response.status)
  res.writeHead(response.status, { 'content-type': response.headers.get('content-type') ?? 'application/octet-stream' })
  res.flushHeaders()
  if (!response.body) return void res.end()
  try {
    for await (const chunk of response.body) {
      f.counted(chunk.byteLength)
      if (!res.write(chunk)) await once(res, 'drain')
    }
    res.end()
  } catch {
    // the stream broke off upstream, or the runner left: the runner sees a broken stream either way
    res.destroy()
  }
}

// started as a command: the key from the environment control gave this container, and nothing else
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  let upstream: Endpoint & { readonly apiKey: string }
  try {
    upstream = bitdeerEndpoint(process.env)
  } catch (err) {
    console.error(`model proxy: ${err instanceof Error ? err.message : String(err)}`)
    process.exit(1)
  }
  const proxy = await startProxy({ upstream, port: PROXY_PORT, host: '0.0.0.0' })
  console.log(`model proxy: listening on :${PROXY_PORT}, forwarding ${CHAT_PATH} to ${BITDEER_HOST}`)
  // as PID 1 in its container, node would otherwise ignore `docker stop`
  for (const signal of ['SIGTERM', 'SIGINT'] as const) {
    process.on(signal, () => void proxy.close().then(() => process.exit(0)))
  }
}
