// Typed API client. `schema.ts` is generated from the backend's OpenAPI (`npm run gen:api`),
// so the frontend's types cannot drift from the backend.
import createClient from 'openapi-fetch'
import type { components, paths } from './schema'

export type Task = components['schemas']['Task']
export type Subtask = components['schemas']['Subtask']
export type WorldClock = components['schemas']['WorldClock']
export type TaskList = components['schemas']['TaskList']
export type Activity = components['schemas']['Activity']
export type Priority = Task['priority']
export type TaskCreate = components['schemas']['TaskCreate']
export type TaskUpdate = components['schemas']['TaskUpdate']

// Every change made from the UI is logged with actor "ui".
export const api = createClient<paths>({ baseUrl: '/api', headers: { 'X-Actor': 'ui' } })

// openapi-fetch returns { data } or { error }; turn an error into a readable exception.
export async function unwrap<T>(call: Promise<{ data?: T; error?: unknown }>): Promise<T> {
  const { data, error } = await call
  if (error !== undefined) {
    const detail = (error as { detail?: unknown }).detail
    throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail ?? error))
  }
  return data as T
}
