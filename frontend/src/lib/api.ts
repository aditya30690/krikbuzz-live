// Thin JSON client for the Krikbuzz API. Errors carry the HTTP status, the server's
// `detail` message and, for 429, the retry delay.

export class ApiError extends Error {
  status: number
  retryAfter?: number
  constructor(status: number, message: string, retryAfter?: number) {
    super(message)
    this.status = status
    this.retryAfter = retryAfter
  }
}

const TOKEN_KEY = 'kb.token'
export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t: string | null) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY)),
}

function message(status: number, body: unknown): string {
  const d = (body as { detail?: unknown } | null)?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d) && d[0]?.msg) return String(d[0].msg).replace(/^Value error, /, '')
  if (status === 0) return 'Network error: check your connection.'
  if (status === 502 || status === 503 || status === 504) return 'The live server is unreachable right now; retrying automatically.'
  if (status >= 500) return 'The server is having a moment. Please try again.'
  return `Request failed (${status})`
}

export async function api<T>(path: string, init: { method?: string; body?: unknown; signal?: AbortSignal } = {}): Promise<T> {
  const headers: Record<string, string> = {}
  const token = tokenStore.get()
  if (token) headers.Authorization = `Bearer ${token}`
  if (init.body !== undefined) headers['Content-Type'] = 'application/json'
  let r: Response
  try {
    r = await fetch(path, {
      method: init.method ?? (init.body !== undefined ? 'POST' : 'GET'),
      headers,
      body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
      signal: init.signal,
    })
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new ApiError(0, message(0, null))
  }
  const body = await r.json().catch(() => null)
  if (!r.ok) {
    if (r.status === 401 && token) window.dispatchEvent(new Event('kb:unauthorized'))
    const ra = Number(r.headers.get('Retry-After') ?? (body as { retryAfter?: number })?.retryAfter)
    throw new ApiError(r.status, message(r.status, body), Number.isFinite(ra) ? ra : undefined)
  }
  return body as T
}
