import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { BridgeReport } from '../bridge.ts'
import type { Health, Verdict } from '../control.ts'
import { label } from '../infra.ts'

const healthy: Health = { ok: true, services: { db: 'ok', backend: 'ok', mcp: 'ok' } }
const backendDown: Health = {
  ok: false,
  services: { db: 'ok', backend: 'down: ConnectError', mcp: 'ok' },
  error: 'HTTP 503'
}
const unreachable: Health = { ok: false, services: null, error: 'fetch failed (ECONNREFUSED)' }
const clean: BridgeReport = { setup: [], calls: [], tools: null, infra: { ok: true, reasons: [] } }
const flagged: BridgeReport = {
  setup: [],
  calls: [],
  tools: null,
  infra: { ok: false, reasons: ['todo__complete_task (c1): env backend_unreachable: POST /tasks/5/complete: ConnectError'] }
}
const verdict = (passed: boolean): Verdict => ({ task: 'todo/001', passed, reasons: [], warnings: [], details: {} })

test('a clean attempt takes the verdict', () => {
  const base = { preHealth: healthy, postHealth: healthy, bridge: clean, errors: [] }
  assert.deepEqual(label({ ...base, verdict: verdict(true) }), { label: 'PASS', reasons: [] })
  assert.deepEqual(label({ ...base, verdict: verdict(false) }), { label: 'FAIL', reasons: [] })
})

test('an env down before the start is INFRA, and says what was down', () => {
  assert.deepEqual(label({ preHealth: backendDown, errors: [] }), {
    label: 'INFRA',
    reasons: ['env unhealthy before start: backend down: ConnectError']
  })
  assert.match(label({ preHealth: unreachable, errors: [] }).reasons[0], /ECONNREFUSED/)
})

test('an infra call outweighs a PASS verdict', () => {
  const result = label({ preHealth: healthy, postHealth: healthy, bridge: flagged, errors: [], verdict: verdict(true) })
  assert.equal(result.label, 'INFRA')
  assert.deepEqual(result.reasons, flagged.infra.reasons)
})

test('an env down after the run is INFRA', () => {
  const result = label({ preHealth: healthy, postHealth: backendDown, bridge: clean, errors: [], verdict: verdict(false) })
  assert.deepEqual(result, { label: 'INFRA', reasons: ['env unhealthy after the run: backend down: ConnectError'] })
})

test('a failed control call or setup is INFRA', () => {
  const result = label({ preHealth: healthy, bridge: clean, errors: ['verify failed: /verify: HTTP 500 boom'] })
  assert.deepEqual(result, { label: 'INFRA', reasons: ['verify failed: /verify: HTTP 500 boom'] })
})

test('no verdict and no other reason is still INFRA', () => {
  assert.deepEqual(label({ preHealth: healthy, postHealth: healthy, bridge: clean, errors: [] }), {
    label: 'INFRA',
    reasons: ['no verdict']
  })
})

test('the run is judged on the date it was stamped with, or it is INFRA', () => {
  const base = { preHealth: healthy, postHealth: healthy, bridge: clean, errors: [] }
  const judged = (today: string): Verdict => ({ ...verdict(true), details: { today } })
  assert.deepEqual(label({ ...base, verdict: judged('2026-12-03'), today: '2026-12-03' }), { label: 'PASS', reasons: [] })
  assert.deepEqual(label({ ...base, verdict: judged('2026-12-03'), today: '2026-12-05' }), {
    label: 'INFRA',
    reasons: ['clock: run stamped 2026-12-05, verifier used 2026-12-03']
  })
  assert.equal(label({ ...base, verdict: verdict(false), today: '2026-12-03' }).label, 'FAIL', 'no date in the verdict: no check')
})
