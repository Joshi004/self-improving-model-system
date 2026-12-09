// The env's control door (envs/<env>/control/app.py): health, reset, verify. Never the agent's.

const TIMEOUT_MS = 10_000

export interface Health {
  readonly ok: boolean
  // per service, e.g. { db: 'ok', backend: 'down: ConnectError', mcp: 'ok' }; null when unreachable
  readonly services: Record<string, string> | null
  readonly error?: string
}

export interface Verdict {
  readonly task: string
  readonly passed: boolean
  readonly reasons: string[]
  readonly warnings: string[]
  readonly details: Record<string, unknown>
}

export class ControlError extends Error {
  override name = 'ControlError'
}

export interface Control {
  // never throws: an unhealthy or unreachable env is an answer, not an error
  health(): Promise<Health>
  reset(): Promise<void>
  verify(task: string): Promise<Verdict>
}

export function controlClient(baseUrl: string, token: string, timeoutMs = TIMEOUT_MS): Control {
  async function post(path: string, body?: unknown): Promise<unknown> {
    let response: Response
    try {
      response = await fetch(`${baseUrl}${path}`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: AbortSignal.timeout(timeoutMs)
      })
    } catch (err) {
      throw new ControlError(`${path}: ${errorText(err)}`)
    }

    if (!response.ok) {
      throw new ControlError(`${path}: HTTP ${response.status} ${(await response.text()).slice(0, 500)}`)
    }

    return response.json()
  }

  return {
    async health() {
      try {
        const response = await fetch(`${baseUrl}/health`, { signal: AbortSignal.timeout(timeoutMs) })
        const body = (await response.json().catch(() => null)) as Record<string, unknown> | null
        // FastAPI puts the 503's per-service status under `detail`
        const services = (response.ok ? body : body?.detail) as Record<string, string> | null
        return response.ok
          ? { ok: true, services }
          : { ok: false, services: services ?? null, error: `HTTP ${response.status}` }
      } catch (err) {
        return { ok: false, services: null, error: errorText(err) }
      }
    },

    async reset() {
      await post('/reset')
    },

    async verify(task) {
      return (await post('/verify', { task })) as Verdict
    }
  }
}

export function describeHealth(health: Health): string {
  const down = Object.entries(health.services ?? {}).filter(([, state]) => state !== 'ok')
  if (down.length) return down.map(([service, state]) => `${service} ${state}`).join(', ')
  return health.error ?? 'unknown'
}

function errorText(err: unknown): string {
  if (!(err instanceof Error)) return String(err)
  const cause = (err as { cause?: { code?: string } }).cause?.code
  return cause ? `${err.message} (${cause})` : err.message
}
