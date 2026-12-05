// One label per attempt (docs/04, B1). INFRA means our env or runner failed, so the
// attempt says nothing about the model: keep it on disk, never use it as data.

import type { BridgeReport } from './bridge.ts'
import type { ModelReport } from './openai-round.ts'
import { describeHealth, type Health, type Verdict } from './control.ts'

export type Label = 'PASS' | 'FAIL' | 'INFRA'

export interface AttemptFacts {
  readonly preHealth: Health
  // absent when the attempt stopped before the model finished
  readonly postHealth?: Health | undefined
  readonly bridge?: BridgeReport | undefined
  // a remote model's report (docs/04, R4): a request that got no answer is ours, not the model's
  readonly model?: ModelReport | undefined
  // reset, bridge setup, a crashed run, verify: whatever stopped the attempt
  readonly errors: readonly string[]
  readonly verdict?: Verdict | undefined
  // the world date the run was stamped with (runner-ts/clock.ts); the verifier must have used the same
  readonly today?: string | undefined
}

export interface Labelled {
  readonly label: Label
  readonly reasons: string[]
}

export const EXIT_CODE: Record<Label, number> = { PASS: 0, FAIL: 2, INFRA: 3 }

export function label({ preHealth, postHealth, bridge, model, errors, verdict, today }: AttemptFacts): Labelled {
  const reasons: string[] = []
  if (!preHealth.ok) {
    reasons.push(`env unhealthy before start: ${describeHealth(preHealth)}`)
  }

  reasons.push(...errors)
  reasons.push(...(bridge?.infra.reasons ?? []))
  reasons.push(...(model?.infra.reasons ?? []))
  if (postHealth && !postHealth.ok) {
    reasons.push(`env unhealthy after the run: ${describeHealth(postHealth)}`)
  }

  // two dates in one attempt make its verdict meaningless (notes04 §7)
  const judged = verdict?.details.today
  if (today && typeof judged === 'string' && judged !== today) {
    reasons.push(`clock: run stamped ${today}, verifier used ${judged}`)
  }

  if (!verdict && reasons.length === 0) {
    reasons.push('no verdict')
  }

  if (reasons.length) {
    return { label: 'INFRA', reasons }
  }

  return { label: verdict!.passed ? 'PASS' : 'FAIL', reasons: [] }
}
