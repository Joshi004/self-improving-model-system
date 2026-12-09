import assert from 'node:assert/strict'
import { createServer, type Server } from 'node:http'
import type { AddressInfo } from 'node:net'
import { test } from 'node:test'
import { currentTimeAnnotation } from '../../../vendor/qvac-harness/lib/prompt.ts'
import { frozenClock, localIso, worldToday } from '../clock.ts'

async function withApi(answer: (url: string) => { status: number; body: string } | null, run: (url: string) => Promise<void>) {
  const server: Server = createServer((req, res) => {
    const reply = answer(req.url ?? '')
    if (!reply) return // never answers: a stalled env
    res.writeHead(reply.status, { 'Content-Type': 'application/json' }).end(reply.body)
  })
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve))
  try {
    await run(`http://127.0.0.1:${(server.address() as AddressInfo).port}`)
  } finally {
    server.closeAllConnections()
    await new Promise((resolve) => server.close(resolve))
  }
}

test('the frozen clock stamps the world date at a fixed hour, every time', () => {
  const clock = frozenClock('2026-12-03')
  assert.equal(clock.now(), clock.now())
  assert.match(currentTimeAnnotation(new Date(clock.now())), /^\[Current local time: Thursday 2026-12-03 10:00:00 \(UTC[+-]\d\d:\d\d\)\]$/)
  assert.match(localIso(clock.at), /^2026-12-03T10:00:00[+-]\d\d:\d\d$/)
  assert.throws(() => frozenClock('Dec 3'), /not a date/)
})

test('the world date is read from the env API', async () => {
  await withApi(
    (url) => (url === '/meta/today' ? { status: 200, body: '{"today": "2026-12-03"}' } : { status: 404, body: '{}' }),
    async (url) => assert.equal(await worldToday(url), '2026-12-03')
  )
})

test('a bad answer, an error status or no answer stops the attempt', async () => {
  await withApi(
    () => ({ status: 200, body: '{"today": "tomorrow"}' }),
    async (url) => assert.rejects(worldToday(url), /expected \{"today": "YYYY-MM-DD"\}, got "tomorrow"/)
  )
  await withApi(
    () => ({ status: 500, body: 'boom' }),
    async (url) => assert.rejects(worldToday(url), /HTTP 500/)
  )
  await withApi(
    () => null,
    async (url) => assert.rejects(worldToday(url, 100), /meta\/today/)
  )
})
