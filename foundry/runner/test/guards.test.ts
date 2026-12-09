import assert from 'node:assert/strict'
import { test } from 'node:test'
import { CONTEXT_OVERFLOW_MESSAGE } from '../../../vendor/qvac-harness/index.ts'
import { harnessErrorReason, toolGuard } from '../guards.ts'

const TASK = ['todo__list_tasks', 'todo__complete_task']

test("the task's tools and the harness's tool_search are allowed", () => {
  const check = toolGuard(TASK)
  assert.equal(check([], 'round 1'), null)
  assert.equal(check(['tool_search', 'todo__list_tasks', 'todo__complete_task'], 'round 1'), null)
})

test('any other tool is refused, and named once', () => {
  const check = toolGuard(TASK)
  assert.equal(
    check(['todo__list_tasks', 'exec', 'update_plan', 'exec'], 'round 2'),
    "tool allowlist (round 2): offered exec, update_plan, not in the task's tools"
  )
  // a near name is not the name
  assert.match(check(['todo__list_task'], 'round 1')!, /offered todo__list_task,/)
})

test('a harness error is infra unless it is the model running out of budget or window', () => {
  const budgetHit = 'budget reached: 10 requests, 5000 tokens (limits 10, 100000)'
  assert.equal(
    harnessErrorReason({ type: 'error', message: 'failed to decode next token', name: 'Error' }, { budgetHit: null }),
    'harness error (Error): failed to decode next token'
  )
  assert.equal(harnessErrorReason({ type: 'error', message: 'model load failed' }, { budgetHit: null }), 'harness error: model load failed')
  assert.equal(harnessErrorReason({ type: 'error', message: CONTEXT_OVERFLOW_MESSAGE }, { budgetHit: null }), null)
  assert.equal(harnessErrorReason({ type: 'error', message: budgetHit }, { budgetHit }), null)
  // the budget text excuses only a run whose budget was in fact reached
  assert.match(harnessErrorReason({ type: 'error', message: budgetHit }, { budgetHit: null })!, /^harness error/)
})
