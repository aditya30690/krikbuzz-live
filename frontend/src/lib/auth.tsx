import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, tokenStore } from './api'
import { syncPush } from './push'

export type Prefs = { celebrations?: boolean; celebrationsFull?: boolean; wicketAlerts?: boolean; boundaryAlerts?: boolean; matchAlerts?: boolean; sounds?: boolean }
export type User = {
  id: string
  email: string
  name: string
  role: 'fan' | 'admin'
  createdAt: string
  favoriteTeam?: string | null
  avatar?: string | null
  prefs?: Prefs
}
export type Session = { token: string; user: User }
type AuthState = {
  user: User | null
  ready: boolean
  login: (email: string, password: string) => Promise<User>
  signup: (email: string, password: string, name: string) => Promise<User>
  logout: () => void
  /** Store a session returned by reset, passkey login or password change. */
  accept: (r: Session) => User
  /** PATCH /api/auth/me and keep the returned user. */
  update: (patch: { name?: string; favoriteTeam?: string; avatar?: string | null; prefs?: Prefs }) => Promise<User>
}

const Ctx = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [ready, setReady] = useState(!tokenStore.get())

  useEffect(() => {
    if (!tokenStore.get()) return
    api<{ user: User }>('/api/auth/me')
      .then((r) => setUser(r.user))
      .catch(() => tokenStore.set(null))
      .finally(() => setReady(true))
  }, [])

  // A browser that already allowed alerts is re-attached to whoever signs in on it.
  const uid = user?.id
  useEffect(() => {
    if (uid) syncPush().catch(() => undefined)
  }, [uid])

  useEffect(() => {
    const drop = () => {
      tokenStore.set(null)
      setUser(null)
    }
    window.addEventListener('kb:unauthorized', drop)
    return () => window.removeEventListener('kb:unauthorized', drop)
  }, [])

  const accept = useCallback((r: Session) => {
    tokenStore.set(r.token)
    setUser(r.user)
    return r.user
  }, [])

  const value = useMemo<AuthState>(
    () => ({
      user,
      ready,
      login: (email, password) => api<{ token: string; user: User }>('/api/auth/login', { body: { email, password } }).then(accept),
      signup: (email, password, name) =>
        api<{ token: string; user: User }>('/api/auth/signup', { body: { email, password, name: name || undefined } }).then(accept),
      logout: () => {
        tokenStore.set(null)
        setUser(null)
      },
      accept,
      update: (patch) =>
        api<{ user: User }>('/api/auth/me', { method: 'PATCH', body: patch }).then((r) => {
          setUser(r.user)
          return r.user
        }),
    }),
    [user, ready, accept],
  )
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useAuth() {
  const v = useContext(Ctx)
  if (!v) throw new Error('useAuth outside AuthProvider')
  return v
}
