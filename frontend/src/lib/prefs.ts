// Celebration toggle: stored per device, and in the account (prefs.celebrations) when signed in.
import { useCallback, useSyncExternalStore } from 'react'
import { useAuth } from './auth'

const KEY = 'kb.fx'
const listeners = new Set<() => void>()
const read = () => localStorage.getItem(KEY) !== 'off'

export function useCelebrations() {
  const { user, update } = useAuth()
  const local = useSyncExternalStore(
    (fn) => {
      listeners.add(fn)
      return () => listeners.delete(fn)
    },
    read,
  )
  const on = user?.prefs?.celebrations ?? local
  const set = useCallback(
    (v: boolean) => {
      localStorage.setItem(KEY, v ? 'on' : 'off')
      listeners.forEach((l) => l())
      if (user) update({ prefs: { ...user.prefs, celebrations: v } }).catch(() => undefined)
    },
    [user, update],
  )
  return [on, set] as const
}
