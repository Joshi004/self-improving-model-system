import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { harnessPin } from '../provenance.ts'

test('harnessPin names the submodule commit', () => {
  const dir = fileURLToPath(new URL('../../../vendor/qvac-harness/', import.meta.url))
  const expected = execFileSync('git', ['-C', dir, 'rev-parse', 'HEAD'], { encoding: 'utf8' }).trim()
  const pin = harnessPin()
  assert.equal(pin.commit, expected)
  assert.equal(typeof pin.dirty, 'boolean')
})

test('harnessPin says null, not a guess, outside a checkout', () => {
  assert.deepEqual(harnessPin(new URL('file:///')), { commit: null, dirty: null })
})
