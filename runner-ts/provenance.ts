// Where an attempt's harness code came from (docs/04, B3). The rendered tool definitions and the
// rest of the prompt depend on it, and docs/03 says data is recorded at a pinned harness commit.

import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const HARNESS_DIR = new URL('../vendor/qvac-harness/', import.meta.url)

export interface HarnessPin {
  // null when git cannot tell (no git, not a checkout)
  readonly commit: string | null
  // true when the checkout has local changes: the commit alone does not describe the code
  readonly dirty: boolean | null
}

export function harnessPin(dir: URL = HARNESS_DIR): HarnessPin {
  const git = (...args: string[]) =>
    execFileSync('git', ['-C', fileURLToPath(dir), ...args], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim()
  let commit: string | null = null
  let dirty: boolean | null = null
  try {
    commit = git('rev-parse', 'HEAD')
  } catch {}
  try {
    dirty = git('status', '--porcelain').length > 0
  } catch {}
  return { commit, dirty }
}
