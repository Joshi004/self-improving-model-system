import assert from 'node:assert/strict'
import { test } from 'node:test'
import { loadRunnerConfig, parseRunnerConfig, selectedModel } from '../models.ts'

const remote = { type: 'remote', id: 'vendor/big', student: 'Qwen3.5-2B-Q4_K_M', ctxSize: 8192 }
const base = {
  model: 'local',
  models: { local: { type: 'local', id: 'Qwen3.5-2B-Q4_K_M' }, big: remote },
  budget: { requests: 10, tokens: 1000 }
}
const withModels = (models: Record<string, unknown>, model = 'big') => ({ ...base, model, models })

test('the shipped config loads, and every entry in it can be selected', () => {
  const config = loadRunnerConfig()
  assert.ok(config.models[config.model])
  for (const name of Object.keys(config.models)) {
    assert.equal(selectedModel(config, name).name, name)
  }
})

test('the config chooses, unless MODEL names another entry for this run', () => {
  const config = parseRunnerConfig(base)
  assert.deepEqual(selectedModel(config), {
    name: 'local',
    source: 'config',
    type: 'local',
    local: { id: 'Qwen3.5-2B-Q4_K_M' }
  })
  const chosen = selectedModel(config, 'big')
  assert.equal(chosen.source, 'MODEL override')
  assert.equal(chosen.type, 'remote')
  assert.equal(selectedModel(config, '  ').source, 'config', 'an empty MODEL is no override')
})

test('a remote entry becomes a RemoteModel, with the top-level budget unless it has its own', () => {
  const config = parseRunnerConfig(withModels({ big: remote, own: { ...remote, budget: { requests: 2, tokens: 3 } } }))
  const big = selectedModel(config, 'big')
  assert.ok(big.type === 'remote')
  assert.deepEqual(big.remote, {
    name: 'big',
    remoteId: 'vendor/big',
    student: 'Qwen3.5-2B-Q4_K_M',
    ctxSize: 8192,
    noThinking: null,
    thinkingRoom: 0,
    budget: { requests: 10, tokens: 1000 }
  })
  const own = selectedModel(config, 'own')
  assert.ok(own.type === 'remote')
  assert.deepEqual(own.remote.budget, { requests: 2, tokens: 3 })
})

test('mistakes stop the run before it starts, naming the field', () => {
  const cases: [unknown, RegExp][] = [
    [{ ...base, model: 'glm5' }, /model: unknown model "glm5"; known: local, big/],
    [withModels({ big: { ...remote, type: 'cloud' } }), /models\.big\.type must be "local" or "remote"/],
    [withModels({ big: { ...remote, id: '' } }), /models\.big\.id must be a non-empty string/],
    [withModels({ big: { ...remote, student: undefined } }), /models\.big\.student/],
    [withModels({ big: { ...remote, ctxSize: 2048 } }), /models\.big\.ctxSize must be at least 4096/],
    [withModels({ big: { ...remote, ctxSize: 8192.5 } }), /models\.big\.ctxSize must be a whole number/],
    [{ ...withModels({ big: remote }), budget: { requests: 0, tokens: 1 } }, /budget\.requests/],
    [{ ...withModels({ big: remote }), budget: undefined }, /models\.big has no budget/],
    [withModels({ big: { ...remote, noThinking: 'off' } }), /models\.big\.noThinking must be an object/]
  ]
  for (const [raw, message] of cases) {
    assert.throws(() => parseRunnerConfig(raw), message)
  }

  assert.throws(() => selectedModel(parseRunnerConfig(base), 'nope'), /MODEL: unknown model "nope"/)
})
