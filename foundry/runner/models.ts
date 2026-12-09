// Which model a run uses, read from config/runner.json (docs/03, Phase 1.5; config/README.md).
//
// A local model runs on this machine. A remote model answers through foundry/runner/openai-round.ts,
// while the harness runs the loop for its `student`: the student's prompts, tool rendering and
// sampler, at the window `ctxSize` we simulate for it. That window is the only knob for
// summarising: the harness folds at a fixed share of it (Fold.TIERS: 75–95%), so the teacher
// summarises where the student would. Token counts are the teacher's (notes04 §2).

import { readFileSync } from 'node:fs'

export const RUNNER_CONFIG = new URL('../../config/runner.json', import.meta.url)

// the harness never folds a window below this (Fold.FLOOR)
export const MIN_CTX_SIZE = 4_096

export interface Budget {
  readonly requests: number
  readonly tokens: number
}

export interface RemoteModel {
  readonly name: string
  // the provider's model id
  readonly remoteId: string
  // the harness catalogue name the run is prepared for
  readonly student: string
  readonly ctxSize: number
  // body fields that turn thinking off; null when the model has none, so it always thinks
  readonly noThinking: Readonly<Record<string, unknown>> | null
  // added to a harness output cap (`predict`) when thinking cannot be turned off, since the
  // provider counts thinking against max_tokens
  readonly thinkingRoom: number
  // per attempt: past either, the next request is refused and the run ends (a model loop is bounded)
  readonly budget: Budget
}

export type ModelEntry =
  | { readonly type: 'local'; readonly id: string }
  | Omit<RemoteModel, 'name'> & { readonly type: 'remote' }

export interface RunnerConfig {
  readonly model: string
  readonly models: Readonly<Record<string, ModelEntry>>
}

// source: who chose it; Foundry control writes 'config' or '--model' into spec.json
export type SelectedModel = { readonly name: string; readonly source: 'config' | 'MODEL override' | '--model' } & (
  | { readonly type: 'local'; readonly local: { readonly id: string } }
  | { readonly type: 'remote'; readonly remote: RemoteModel }
)

export function loadRunnerConfig(file: URL | string = RUNNER_CONFIG): RunnerConfig {
  let raw: unknown
  try {
    raw = JSON.parse(readFileSync(file, 'utf8'))
  } catch (err) {
    throw new Error(`${String(file)}: ${err instanceof Error ? err.message : String(err)}`)
  }

  return parseRunnerConfig(raw)
}

export function parseRunnerConfig(raw: unknown): RunnerConfig {
  const top = object(raw, 'the config')
  const budget = parseBudget(top.budget, 'budget')
  const models = object(top.models, 'models')
  const entries = Object.fromEntries(
    Object.entries(models).map(([name, entry]) => [name, parseEntry(entry, `models.${name}`, budget)])
  )
  const config = { model: text(top.model, 'model'), models: entries }
  known(config, config.model, 'model')

  return config
}

// The config's choice, unless MODEL names another entry for this one run.
export function selectedModel(config: RunnerConfig, override?: string): SelectedModel {
  const name = override?.trim() || config.model
  const source = override?.trim() ? 'MODEL override' : 'config'
  const entry = known(config, name, override?.trim() ? 'MODEL' : 'model')
  if (entry.type === 'local') {
    return { name, source, type: 'local', local: { id: entry.id } }
  }

  const { type: _type, ...remote } = entry
  return { name, source, type: 'remote', remote: { name, ...remote } }
}

// One entry of models; a remote one without its own budget takes defaultBudget.
export function parseEntry(raw: unknown, at: string, defaultBudget: Budget | undefined): ModelEntry {
  const entry = object(raw, at)
  if (entry.type === 'local') {
    return { type: 'local', id: text(entry.id, `${at}.id`) }
  }

  if (entry.type !== 'remote') {
    throw new Error(`${at}.type must be "local" or "remote", got ${JSON.stringify(entry.type)}`)
  }

  const ctxSize = whole(entry.ctxSize, `${at}.ctxSize`)
  if (ctxSize < MIN_CTX_SIZE) {
    throw new Error(`${at}.ctxSize must be at least ${MIN_CTX_SIZE} (the harness never summarises below it), got ${ctxSize}`)
  }

  const budget = entry.budget === undefined ? defaultBudget : parseBudget(entry.budget, `${at}.budget`)
  if (!budget) {
    throw new Error(`${at} has no budget, and there is no top-level budget`)
  }

  return {
    type: 'remote',
    remoteId: text(entry.id, `${at}.id`),
    student: text(entry.student, `${at}.student`),
    ctxSize,
    noThinking: entry.noThinking === undefined ? null : object(entry.noThinking, `${at}.noThinking`),
    thinkingRoom: entry.thinkingRoom === undefined ? 0 : whole(entry.thinkingRoom, `${at}.thinkingRoom`, 0),
    budget
  }
}

function parseBudget(raw: unknown, at: string): Budget | undefined {
  if (raw === undefined) return undefined
  const budget = object(raw, at)
  return { requests: whole(budget.requests, `${at}.requests`), tokens: whole(budget.tokens, `${at}.tokens`) }
}

function known(config: { models: Readonly<Record<string, ModelEntry>> }, name: string, at: string): ModelEntry {
  const entry = config.models[name]
  if (!entry) {
    throw new Error(`${at}: unknown model "${name}"; known: ${Object.keys(config.models).join(', ')}`)
  }

  return entry
}

function object(raw: unknown, at: string): Record<string, unknown> {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) throw new Error(`${at} must be an object`)
  return raw as Record<string, unknown>
}

function text(raw: unknown, at: string): string {
  if (typeof raw !== 'string' || !raw.trim()) throw new Error(`${at} must be a non-empty string`)
  return raw
}

function whole(raw: unknown, at: string, min = 1): number {
  if (typeof raw !== 'number' || !Number.isInteger(raw) || raw < min) {
    throw new Error(`${at} must be a whole number of at least ${min}, got ${JSON.stringify(raw)}`)
  }

  return raw
}
