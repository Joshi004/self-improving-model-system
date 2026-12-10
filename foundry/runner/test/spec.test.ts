import assert from 'node:assert/strict'
import { test } from 'node:test'
import { parseSpec } from '../spec.ts'

const remoteEntry = {
  type: 'remote',
  id: 'zai-org/GLM-5.3-Flash',
  student: 'Qwen3.5-2B-Q4_K_M',
  ctxSize: 32768,
  thinkingRoom: 8192,
  budget: { requests: 60, tokens: 1500000 }
}
const good = {
  v: 4,
  attemptId: '2026-12-09T14-02-11Z_todo-001_a3f9c1',
  task: { id: 'todo/001', env: 'todo', hash: 'sha256:abc' },
  prompt: 'Mark every overdue task in my Home list as done.',
  today: '2026-12-03',
  time: '10:00:00',
  model: { name: 'glm-5.3-flash', source: 'config', entry: remoteEntry },
  modelUrl: null,
  mcp: { name: 'todo', url: 'http://localhost:8100/mcp' },
  tools: ['todo__list_tasks', 'todo__complete_task'],
  run: { defer: true, maxToolRounds: 10 },
  log: { nextSeq: 5 }
}
const without = (key: string) => Object.fromEntries(Object.entries(good).filter(([k]) => k !== key))

test('a spec written by control parses, with its model resolved', () => {
  const spec = parseSpec(good)
  assert.equal(spec.task.id, 'todo/001')
  assert.equal(spec.run.maxToolRounds, 10)
  assert.equal(spec.log.nextSeq, 5)
  assert.equal(spec.model.type, 'remote')
  assert.equal(spec.model.source, 'config')
  if (spec.model.type === 'remote') {
    assert.equal(spec.model.remote.name, 'glm-5.3-flash')
    assert.equal(spec.model.remote.student, 'Qwen3.5-2B-Q4_K_M')
    assert.deepEqual(spec.model.remote.budget, { requests: 60, tokens: 1500000 })
  }
})

test('a local model needs no budget', () => {
  const spec = parseSpec({ ...good, model: { name: 'local', source: '--model', entry: { type: 'local', id: 'Qwen3.5-2B-Q4_K_M' } } })
  assert.equal(spec.modelUrl, null)
  assert.deepEqual(spec.model, { name: 'local', source: '--model', type: 'local', local: { id: 'Qwen3.5-2B-Q4_K_M' } })
})

test('a missing or unknown field is refused, and named', () => {
  assert.throws(() => parseSpec(without('today')), /spec\.today: missing/)
  assert.throws(() => parseSpec(without('time')), /spec\.time: missing/)
  assert.throws(() => parseSpec({ ...good, token: 'x' }), /spec\.token: unknown field/)
  assert.throws(() => parseSpec({ ...good, run: { defer: true } }), /spec\.run\.maxToolRounds: missing/)
  assert.throws(() => parseSpec(without('log')), /spec\.log: missing/)
})

test('another spec version is refused', () => {
  assert.throws(() => parseSpec({ ...good, v: 3 }), /spec\.v: this runner reads version 4, got 3/)
})

test('a remote model in a container is sent through the model proxy: modelUrl, plain http, no key', () => {
  const spec = parseSpec({ ...good, modelUrl: 'http://foundry-proxy-a1:8080/v1' })
  assert.equal(spec.modelUrl, 'http://foundry-proxy-a1:8080/v1')
  assert.equal(parseSpec(good).modelUrl, null)
  assert.throws(() => parseSpec(without('modelUrl')), /spec\.modelUrl: missing/)
  assert.throws(() => parseSpec({ ...good, modelUrl: '' }), /spec\.modelUrl must be a non-empty string/)
  assert.throws(() => parseSpec({ ...good, modelUrl: 'not a url' }), /spec\.modelUrl: not a URL/)
  assert.throws(() => parseSpec({ ...good, modelUrl: 'https://api-inference.bitdeer.ai/v1' }), /spec\.modelUrl: the model proxy is plain http/)
  const local = { name: 'local', source: '--model', entry: { type: 'local', id: 'Qwen3.5-2B-Q4_K_M' } }
  assert.throws(() => parseSpec({ ...good, model: local, modelUrl: 'http://p:8080/v1' }), /spec\.modelUrl must be null for a local model/)
})

test('bad values are refused', () => {
  assert.throws(() => parseSpec({ ...good, today: '03/12/2026' }), /spec\.today/)
  for (const time of ['10:00', '24:00:00', '9:30:00', '10:00:00Z', '']) {
    assert.throws(() => parseSpec({ ...good, time }), /spec\.time/, time)
  }
  assert.throws(() => parseSpec({ ...good, tools: [] }), /spec\.tools/)
  assert.throws(() => parseSpec({ ...good, mcp: { name: 'todo', url: 'not a url' } }), /spec\.mcp\.url/)
  assert.throws(() => parseSpec({ ...good, run: { defer: 'yes', maxToolRounds: 10 } }), /spec\.run\.defer/)
  assert.throws(() => parseSpec({ ...good, run: { defer: true, maxToolRounds: 0 } }), /spec\.run\.maxToolRounds/)
  assert.throws(() => parseSpec({ ...good, log: { nextSeq: 0 } }), /spec\.log\.nextSeq/)
  assert.throws(() => parseSpec({ ...good, log: { nextSeq: 2.5 } }), /spec\.log\.nextSeq/)
  assert.throws(() => parseSpec({ ...good, model: { ...good.model, source: 'MODEL override' } }), /spec\.model\.source/)
})

test('a bad model entry is refused by the same checks as config/runner.json', () => {
  const { budget: _budget, ...noBudget } = remoteEntry
  assert.throws(() => parseSpec({ ...good, model: { ...good.model, entry: noBudget } }), /spec\.model\.entry has no budget/)
  assert.throws(
    () => parseSpec({ ...good, model: { ...good.model, entry: { ...remoteEntry, ctxSize: 100 } } }),
    /spec\.model\.entry\.ctxSize must be at least 4096/
  )
})
