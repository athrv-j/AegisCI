import { useSyncExternalStore } from 'react'
import { API_BASE, ApiError } from '@/lib/api'

/** The free backend host sleeps when idle and needs up to a minute to start. */
export type ServerState = 'ready' | 'waking' | 'unreachable'

const SHOW_AFTER_MS = 2_500
const RETRY_EVERY_MS = 2_000
const GIVE_UP_AFTER_MS = 90_000

let state: ServerState = 'ready'
let waiting: Promise<boolean> | null = null
const listeners = new Set<() => void>()

function setState(next: ServerState) {
  if (state === next) return
  state = next
  listeners.forEach((notify) => notify())
}

const pause = (ms: number) => new Promise((resolve) => window.setTimeout(resolve, ms))

async function poll(): Promise<boolean> {
  const deadline = Date.now() + GIVE_UP_AFTER_MS
  const slow = window.setTimeout(() => setState('waking'), state === 'unreachable' ? 0 : SHOW_AFTER_MS)
  try {
    while (Date.now() < deadline) {
      try {
        const res = await fetch(`${API_BASE}/api/health`, {
          cache: 'no-store',
          signal: AbortSignal.timeout(deadline - Date.now()),
        })
        if (res.ok) {
          window.clearTimeout(slow)
          setState('ready')
          return true
        }
      } catch {
        // Still starting, or offline. Ask again.
      }
      await pause(RETRY_EVERY_MS)
    }
    setState('unreachable')
    return false
  } finally {
    window.clearTimeout(slow)
    waiting = null
  }
}

/** Resolves true once the backend answers, or false after about 90 seconds. */
export function waitForServer(): Promise<boolean> {
  waiting ??= poll()
  return waiting
}

/** No answer from the app itself. A sleeping host's 502 has no CORS headers, so it arrives as status 0. */
export function isServerAsleep(err: unknown): boolean {
  return err instanceof ApiError && [0, 502, 503, 504].includes(err.status)
}

/** Runs a request, and once more after waking the server. Only for requests that are safe to repeat. */
export async function withServerWake<T>(request: () => Promise<T>): Promise<T> {
  try {
    return await request()
  } catch (err) {
    if (!isServerAsleep(err) || !(await waitForServer())) throw err
    return request()
  }
}

export function useServerState(): ServerState {
  return useSyncExternalStore(
    (notify) => {
      listeners.add(notify)
      return () => listeners.delete(notify)
    },
    () => state
  )
}
