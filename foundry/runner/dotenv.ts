// Reads KEY=value lines from one .env file. Values are never printed by callers.

import { readFileSync } from 'node:fs'

export function readEnvFile(file: URL): Record<string, string> {
  const pairs = readFileSync(file, 'utf8')
    .split('\n')
    .filter((line) => /^[A-Z_][A-Z0-9_]*=/.test(line))
    .map((line) => line.split(/=(.*)/s).slice(0, 2) as [string, string])
  return Object.fromEntries(pairs)
}
