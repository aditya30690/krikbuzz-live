// Celebration level: 'full' (full-screen broadcast moment, the default), 'minimal' (short band in
// the scoreboard) or 'off'.
// Stored per device, and in the account when signed in (prefs.celebrations = on/off,
// prefs.celebrationsFull = full/minimal), so the API keeps its boolean-only prefs.
import { useCallback, useSyncExternalStore } from 'react'
import { useAuth } from './auth'

export type FxLevel = 'full' | 'minimal' | 'off'
export const FX_LEVELS: FxLevel[] = ['full', 'minimal', 'off']

const KEY = 'kb.fx'
const listeners = new Set<() => void>()
const read = (): FxLevel => {
  const v = localStorage.getItem(KEY)
  return v === 'off' || v === 'minimal' ? v : 'full' // legacy 'on' and unset -> full
}

export function useCelebrations() {
  const { user, update } = useAuth()
  const local = useSyncExternalStore((fn) => {
    listeners.add(fn)
    return () => listeners.delete(fn)
  }, read)
  const p = user?.prefs
  const level: FxLevel = p && p.celebrations !== undefined ? (p.celebrations ? (p.celebrationsFull === false ? 'minimal' : 'full') : 'off') : local
  const set = useCallback(
    (v: FxLevel) => {
      localStorage.setItem(KEY, v)
      listeners.forEach((l) => l())
      if (user) update({ prefs: { ...user.prefs, celebrations: v !== 'off', celebrationsFull: v === 'full' } }).catch(() => undefined)
    },
    [user, update],
  )
  return [level, set] as const
}
