// One label per attempt (docs/04, B1). INFRA means our env or runner failed, so the
// attempt says nothing about the model: keep it on disk, never use it as data.

import type { BridgeReport } from './bridge.ts'
import { describeHealth, type Health, type Verdict } from './control.ts'

export type Label = 'PASS' | 'FAIL' | 'INFRA'

export interface AttemptFacts {
  readonly preHealth: Health
  // absent when the attempt stopped before the model finished
  readonly postHealth?: Health | undefined
  readonly bridge?: BridgeReport | undefined
  // reset, bridge setup, a crashed run, verify: whatever stopped the attempt
  readonly errors: readonly string[]
  readonly verdict?: Verdict | undefined
}

export interface Labelled {
  readonly label: Label
  readonly reasons: string[]
}

export const EXIT_CODE: Record<Label, number> = { PASS: 0, FAIL: 2, INFRA: 3 }

export function label({ preHealth, postHealth, bridge, errors, verdict }: AttemptFacts): Labelled {
  const reasons: string[] = []
  if (!preHealth.ok) {
    reasons.push(`env unhealthy before start: ${describeHealth(preHealth)}`)
  }

  reasons.push(...errors)
  reasons.push(...(bridge?.infra.reasons ?? []))
  if (postHealth && !postHealth.ok) {
    reasons.push(`env unhealthy after the run: ${describeHealth(postHealth)}`)
  }

  if (!verdict && reasons.length === 0) {
    reasons.push('no verdict')
  }

  if (reasons.length) {
    return { label: 'INFRA', reasons }
  }

  return { label: verdict!.passed ? 'PASS' : 'FAIL', reasons: [] }
}
