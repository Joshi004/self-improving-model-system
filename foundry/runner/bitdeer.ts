// Where the Bitdeer key may go, and nowhere else (model-access skill).
//
// Used by the runner on the host (`--host`), which sends the key itself, and by the model proxy
// (foundry/runner/model-proxy.ts), which holds it for a runner in a container. Imports nothing from
// the harness, so the proxy does not load it.

export const BITDEER_HOST = 'api-inference.bitdeer.ai'

export interface Endpoint {
  readonly baseUrl: string
  // absent when the runner talks to the model proxy, which adds the key itself
  readonly apiKey?: string
}

// The only way the real key leaves SIMS: refused for any host but Bitdeer's.
export function bitdeerEndpoint(env: Readonly<Record<string, string | undefined>>): Endpoint & { readonly apiKey: string } {
  const apiKey = env.BITDEER_API_KEY?.trim()
  if (!apiKey) throw new Error('BITDEER_API_KEY is not set in SIMS/.env')
  const baseUrl = (env.BITDEER_BASE_URL || `https://${BITDEER_HOST}/v1`).replace(/\/+$/, '')
  const host = new URL(baseUrl).hostname
  if (host !== BITDEER_HOST) {
    throw new Error(`refusing to send the Bitdeer key to ${host}; only ${BITDEER_HOST} is allowed`)
  }

  return { baseUrl, apiKey }
}

// The model proxy's address, spec.json's `modelUrl` (checked there): no key, it adds its own.
export function proxyEndpoint(url: string): Endpoint {
  return { baseUrl: url.replace(/\/+$/, '') }
}
