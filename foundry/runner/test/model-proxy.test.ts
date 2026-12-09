// The model proxy (phase 2.6) between a client and a stand-in for Bitdeer: what it passes, what it
// adds, what it refuses, and that the key never shows in its log.

import assert from 'node:assert/strict'
import { once } from 'node:events'
import http from 'node:http'
import type { AddressInfo } from 'node:net'
import { test } from 'node:test'
import { CHAT_PATH, startProxy, type ModelProxy } from '../model-proxy.ts'

const KEY = 'test-key-never-logged'
const BODY = JSON.stringify({ model: 'vendor/test-model', stream: true, messages: [{ role: 'user', content: 'secret-ish prompt' }] })

interface Seen {
  readonly method: string | undefined
  readonly url: string | undefined
  readonly headers: http.IncomingHttpHeaders
  readonly body: string
}

interface Upstream {
  readonly url: string
  readonly seen: Seen[]
  close(): Promise<void>
}

async function startUpstream(handle: (req: http.IncomingMessage, res: http.ServerResponse) => void): Promise<Upstream> {
  const seen: Seen[] = []
  const server = http.createServer(async (req, res) => {
    const parts: Buffer[] = []
    for await (const part of req) parts.push(part as Buffer)
    seen.push({ method: req.method, url: req.url, headers: req.headers, body: Buffer.concat(parts).toString('utf8') })
    handle(req, res)
  })
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  const { port } = server.address() as AddressInfo
  return {
    url: `http://127.0.0.1:${port}/v1`,
    seen,
    close: () =>
      new Promise((resolve) => {
        server.closeAllConnections()
        server.close(() => resolve())
      })
  }
}

async function withProxy(
  handle: (req: http.IncomingMessage, res: http.ServerResponse) => void,
  run: (ctx: { proxy: ModelProxy; upstream: Upstream; log: string[] }) => Promise<void>
): Promise<void> {
  const upstream = await startUpstream(handle)
  const log: string[] = []
  const proxy = await startProxy({ upstream: { baseUrl: upstream.url, apiKey: KEY }, log: (line) => log.push(line) })
  try {
    await run({ proxy, upstream, log })
  } finally {
    await proxy.close()
    await upstream.close()
  }
}

const post = (proxy: ModelProxy, init: RequestInit = {}) =>
  fetch(`${proxy.url}/chat/completions`, { method: 'POST', body: BODY, headers: { 'content-type': 'application/json' }, ...init })

const sse = (res: http.ServerResponse, chunks: string[]) => {
  res.writeHead(200, { 'content-type': 'text/event-stream' })
  for (const chunk of chunks) res.write(chunk)
  res.end()
}

test('the body goes upstream unchanged, with the key added and nothing else the client sent', async () => {
  await withProxy(
    (_req, res) => sse(res, ['data: {"a":1}\n\n', 'data: [DONE]\n\n']),
    async ({ proxy, upstream }) => {
      const response = await post(proxy, {
        headers: { 'content-type': 'application/json', authorization: 'Bearer client-made-up', 'x-extra': 'leak?' }
      })
      assert.equal(response.status, 200)
      assert.equal(response.headers.get('content-type'), 'text/event-stream')
      assert.equal(await response.text(), 'data: {"a":1}\n\ndata: [DONE]\n\n')
      const [seen] = upstream.seen
      assert.equal(seen!.method, 'POST')
      assert.equal(seen!.url, '/v1/chat/completions')
      assert.equal(seen!.body, BODY)
      assert.equal(seen!.headers.authorization, `Bearer ${KEY}`)
      assert.equal(seen!.headers['x-extra'], undefined)
      assert.equal(seen!.headers['content-type'], 'application/json')
    }
  )
})

test('the answer streams through as it arrives, not held until the end', async () => {
  let finish!: () => void
  const released = new Promise<void>((resolve) => (finish = resolve))
  await withProxy(
    (_req, res) => {
      res.writeHead(200, { 'content-type': 'text/event-stream' })
      res.write('data: first\n\n')
      void released.then(() => res.end('data: [DONE]\n\n'))
    },
    async ({ proxy }) => {
      const response = await post(proxy)
      const reader = response.body!.getReader()
      // upstream has not ended yet: the first piece must already be here
      const first = await reader.read()
      assert.equal(new TextDecoder().decode(first.value), 'data: first\n\n')
      finish()
      let rest = ''
      for (let part = await reader.read(); !part.done; part = await reader.read()) rest += new TextDecoder().decode(part.value)
      assert.equal(rest, 'data: [DONE]\n\n')
    }
  )
})

test("Bitdeer's errors pass through with their status, so the runner's retry rules still apply", async () => {
  for (const status of [400, 429, 500, 503]) {
    await withProxy(
      (_req, res) => res.writeHead(status, { 'content-type': 'application/json' }).end(`{"error":"code ${status}"}`),
      async ({ proxy }) => {
        const response = await post(proxy)
        assert.equal(response.status, status)
        assert.equal(await response.text(), `{"error":"code ${status}"}`)
      }
    )
  }
})

test('only POST /v1/chat/completions is forwarded; /health answers for the healthcheck', async () => {
  await withProxy(
    (_req, res) => sse(res, []),
    async ({ proxy, upstream }) => {
      const base = proxy.url.replace(/\/v1$/, '')
      assert.equal((await fetch(`${base}/health`)).status, 200)
      assert.equal((await fetch(`${base}/health`, { method: 'POST' })).status, 405)
      assert.equal((await fetch(`${base}${CHAT_PATH}`)).status, 405)
      assert.equal((await fetch(`${base}/v1/models`)).status, 404)
      assert.equal((await fetch(`${base}${CHAT_PATH}?x=1`, { method: 'POST', body: BODY })).status, 404)
      assert.equal((await fetch(`${base}/v1/embeddings`, { method: 'POST', body: BODY })).status, 404)
      assert.equal(upstream.seen.length, 0, 'nothing refused reached upstream')
    }
  )
})

test('no upstream: a 502 the runner treats as worth a retry, not a hang', async () => {
  const upstream = await startUpstream(() => {})
  await upstream.close()
  const proxy = await startProxy({ upstream: { baseUrl: upstream.url, apiKey: KEY }, log: () => {} })
  try {
    const response = await post(proxy)
    assert.equal(response.status, 502)
    assert.match(await response.text(), /model proxy: no answer from upstream/)
  } finally {
    await proxy.close()
  }
})

test('the client going away ends the request upstream too', async () => {
  let upstreamClosed!: () => void
  const closed = new Promise<void>((resolve) => (upstreamClosed = resolve))
  await withProxy(
    (_req, res) => {
      res.writeHead(200, { 'content-type': 'text/event-stream' })
      res.write('data: first\n\n')
      // never ends by itself
      res.on('close', () => upstreamClosed())
    },
    async ({ proxy }) => {
      const controller = new AbortController()
      const response = await post(proxy, { signal: controller.signal })
      await response.body!.getReader().read()
      controller.abort()
      await closed
    }
  )
})

test('an oversized body is refused before anything is sent', async () => {
  await withProxy(
    (_req, res) => sse(res, []),
    async ({ proxy, upstream }) => {
      const response = await post(proxy, { body: 'x'.repeat(16 * 1024 * 1024 + 1) }).catch(() => null)
      // the proxy answers 413, or the socket closes while the body is still being sent
      if (response) assert.equal(response.status, 413)
      assert.equal(upstream.seen.length, 0)
    }
  )
})

test('one log line per request, with no key and no body', async () => {
  await withProxy(
    (_req, res) => sse(res, ['data: [DONE]\n\n']),
    async ({ proxy, log }) => {
      await (await post(proxy)).text()
      await (await fetch(`${proxy.url.replace(/\/v1$/, '')}/v1/models`)).text()
      // the close event that writes the line can land just after the client has its answer
      for (let i = 0; i < 50 && log.length < 2; i++) await new Promise((resolve) => setTimeout(resolve, 10))
      assert.equal(log.length, 2)
      const [chat, refused] = log.map((line) => JSON.parse(line))
      assert.deepEqual([chat.method, chat.path, chat.status], ['POST', CHAT_PATH, 200])
      assert.equal(chat.bytes, 'data: [DONE]\n\n'.length)
      assert.deepEqual([refused.path, refused.status], ['/v1/models', 404])
      const all = log.join('\n')
      assert.equal(all.includes(KEY), false)
      assert.equal(all.includes('secret-ish prompt'), false)
    }
  )
})
