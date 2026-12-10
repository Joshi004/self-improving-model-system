// The runner's input: runs/<attempt>/spec.json, written by Foundry control (src/foundry/attempt.py).
//
// It holds everything one attempt needs and no secret: the task's prompt and tools, the world's date and time,
// the model entry control chose, the MCP URL to reach, and where the runner's lines start in the
// attempt's event log (foundry/runner/events.ts). The runner never reads task.yaml or
// config/runner.json itself; control resolved both.
//
// `modelUrl` says where a remote model's requests go. In a container it is the attempt's model proxy
// (foundry/runner/model-proxy.ts), which holds the key, so the runner has none (phase 2.6). Null on
// the host, where the runner sends to Bitdeer with BITDEER_API_KEY from its environment, and for a
// local model.

import { readFileSync } from 'node:fs'
import { parseEntry, type SelectedModel } from './models.ts'

export const SPEC_VERSION = 4

const FIELDS = ['v', 'attemptId', 'task', 'prompt', 'today', 'time', 'model', 'modelUrl', 'mcp', 'tools', 'run', 'log'] as const
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/
const TIME = /^([01]\d|2[0-3]):[0-5]\d:[0-5]\d$/
const SOURCES = new Set(['config', '--model'])

export interface Spec {
  readonly v: typeof SPEC_VERSION
  readonly attemptId: string
  readonly task: { readonly id: string; readonly env: string; readonly hash: string }
  readonly prompt: string
  // the world's date, YYYY-MM-DD, and its local time of day, HH:MM:SS (GET /meta/today, read by
  // control): the model's turn is stamped with them
  readonly today: string
  readonly time: string
  readonly model: SelectedModel
  // the model proxy's base URL (.../v1), or null: send to Bitdeer with the key from the environment
  readonly modelUrl: string | null
  // the env's MCP door: the bridge's name for the tools (`<name>__<tool>`) and the only URL it reaches
  readonly mcp: { readonly name: string; readonly url: string }
  // the task's allowlist (task.yaml `tools`)
  readonly tools: readonly string[]
  readonly run: { readonly defer: boolean; readonly maxToolRounds: number }
  // the seq of the runner's first line in events.jsonl, next to spec.json; control wrote the ones before
  readonly log: { readonly nextSeq: number }
}

export function readSpec(file: string | URL): Spec {
  let raw: unknown
  try {
    raw = JSON.parse(readFileSync(file, 'utf8'))
  } catch (err) {
    throw new Error(`${String(file)}: ${err instanceof Error ? err.message : String(err)}`)
  }

  return parseSpec(raw)
}

export function parseSpec(raw: unknown): Spec {
  const top = fields(raw, FIELDS, 'spec')
  if (top.v !== SPEC_VERSION) {
    throw new Error(`spec.v: this runner reads version ${SPEC_VERSION}, got ${JSON.stringify(top.v)}`)
  }

  const task = fields(top.task, ['id', 'env', 'hash'] as const, 'spec.task')
  const today = text(top.today, 'spec.today')
  if (!ISO_DATE.test(today) || Number.isNaN(Date.parse(today))) {
    throw new Error(`spec.today: expected YYYY-MM-DD, got ${JSON.stringify(today)}`)
  }

  const time = text(top.time, 'spec.time')
  if (!TIME.test(time) || Number.isNaN(Date.parse(`${today}T${time}`))) {
    throw new Error(`spec.time: expected HH:MM:SS, got ${JSON.stringify(time)}`)
  }

  const model = parseModel(top.model)
  const modelUrl = top.modelUrl === null ? null : text(top.modelUrl, 'spec.modelUrl')
  if (modelUrl !== null) {
    if (model.type !== 'remote') throw new Error('spec.modelUrl must be null for a local model')
    let protocol: string
    try {
      protocol = new URL(modelUrl).protocol
    } catch {
      throw new Error(`spec.modelUrl: not a URL: ${JSON.stringify(modelUrl)}`)
    }
    if (protocol !== 'http:') throw new Error(`spec.modelUrl: the model proxy is plain http, got ${JSON.stringify(modelUrl)}`)
  }

  const mcp = fields(top.mcp, ['name', 'url'] as const, 'spec.mcp')
  const url = text(mcp.url, 'spec.mcp.url')
  try {
    new URL(url)
  } catch {
    throw new Error(`spec.mcp.url: not a URL: ${JSON.stringify(url)}`)
  }

  if (!Array.isArray(top.tools) || top.tools.length === 0) {
    throw new Error('spec.tools must be a non-empty list')
  }

  const tools = top.tools.map((tool, i) => text(tool, `spec.tools[${i}]`))
  const run = fields(top.run, ['defer', 'maxToolRounds'] as const, 'spec.run')
  if (typeof run.defer !== 'boolean') throw new Error('spec.run.defer must be true or false')
  if (typeof run.maxToolRounds !== 'number' || !Number.isInteger(run.maxToolRounds) || run.maxToolRounds < 1) {
    throw new Error(`spec.run.maxToolRounds must be a whole number of at least 1, got ${JSON.stringify(run.maxToolRounds)}`)
  }

  const log = fields(top.log, ['nextSeq'] as const, 'spec.log')
  if (typeof log.nextSeq !== 'number' || !Number.isInteger(log.nextSeq) || log.nextSeq < 1) {
    throw new Error(`spec.log.nextSeq must be a whole number of at least 1, got ${JSON.stringify(log.nextSeq)}`)
  }

  return {
    v: SPEC_VERSION,
    attemptId: text(top.attemptId, 'spec.attemptId'),
    task: { id: text(task.id, 'spec.task.id'), env: text(task.env, 'spec.task.env'), hash: text(task.hash, 'spec.task.hash') },
    prompt: text(top.prompt, 'spec.prompt'),
    today,
    time,
    model,
    modelUrl,
    mcp: { name: text(mcp.name, 'spec.mcp.name'), url },
    tools,
    run: { defer: run.defer, maxToolRounds: run.maxToolRounds },
    log: { nextSeq: log.nextSeq }
  }
}

// The entry exactly as in config/runner.json, checked by the same code; control has already put the
// top-level budget into a remote entry that has none.
function parseModel(raw: unknown): SelectedModel {
  const model = fields(raw, ['name', 'source', 'entry'] as const, 'spec.model')
  const name = text(model.name, 'spec.model.name')
  const source = text(model.source, 'spec.model.source')
  if (!SOURCES.has(source)) {
    throw new Error(`spec.model.source must be "config" or "--model", got ${JSON.stringify(source)}`)
  }

  const entry = parseEntry(model.entry, 'spec.model.entry', undefined)
  const chosen = { name, source: source as 'config' | '--model' }
  if (entry.type === 'local') return { ...chosen, type: 'local', local: { id: entry.id } }
  const { type: _type, ...remote } = entry
  return { ...chosen, type: 'remote', remote: { name, ...remote } }
}

function fields<K extends string>(raw: unknown, names: readonly K[], at: string): Record<K, unknown> {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) throw new Error(`${at} must be an object`)
  const record = raw as Record<string, unknown>
  const unknown = Object.keys(record).find((key) => !(names as readonly string[]).includes(key))
  if (unknown) throw new Error(`${at}.${unknown}: unknown field`)
  const missing = names.find((key) => !(key in record))
  if (missing) throw new Error(`${at}.${missing}: missing`)
  return record as Record<K, unknown>
}

function text(raw: unknown, at: string): string {
  if (typeof raw !== 'string' || !raw.trim()) throw new Error(`${at} must be a non-empty string`)
  return raw
}
