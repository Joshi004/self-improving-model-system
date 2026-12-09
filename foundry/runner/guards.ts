// The runner's guards (phase 2.4): an attempt must not run, unnoticed, in a shape we did not intend.
//
//   toolGuard           the model may be offered only the task's tools and the harness's tool_search
//   harnessErrorReason  a harness `error` event is our failure (INFRA) unless it is the model's doing
//
// Both return an infra reason, or null when all is well. foundry/runner/attempt.ts applies them:
// the tool guard before every remote request (the model round port) and on every `inference-call`
// event (the only place a local run shows its tools), the error rule to every `error` event.

import { CONTEXT_OVERFLOW_MESSAGE } from '../../vendor/qvac-harness/index.ts'
import type { CompletionEvent } from '../../vendor/qvac-harness/index.ts'

// Tools the harness adds itself and a task may not list: tool_search, when tools are deferred.
// Anything else the harness could add (exec, update_plan, transfer_to_agent) comes from options the
// runner does not set, so it is refused like any tool the task does not name.
export const HARNESS_TOOLS: readonly string[] = ['tool_search']

export type ToolCheck = (names: readonly string[], where: string) => string | null

export function toolGuard(taskTools: readonly string[]): ToolCheck {
  const allowed = new Set([...taskTools, ...HARNESS_TOOLS])
  return (names, where) => {
    const extra = [...new Set(names.filter((name) => !allowed.has(name)))]
    return extra.length ? `tool allowlist (${where}): offered ${extra.join(', ')}, not in the task's tools` : null
  }
}

type ErrorEvent = Extract<CompletionEvent, { type: 'error' }>

// The model's own doing, so the verdict stands (FAIL), decided with the owner on 2026-12-09:
// - the remote request budget was reached (the model round throws BudgetExceeded with this text);
// - the context window overflowed after the harness's own folding (the model filled its window).
// Everything else (a model that did not load, an engine crash, a failed request) says nothing
// about the model. The event carries only a message and a name, so the exceptions match on text.
export function harnessErrorReason(event: ErrorEvent, known: { readonly budgetHit: string | null }): string | null {
  if (event.message === CONTEXT_OVERFLOW_MESSAGE) return null
  if (known.budgetHit && event.message.includes(known.budgetHit)) return null
  return `harness error${event.name ? ` (${event.name})` : ''}: ${event.message}`
}
