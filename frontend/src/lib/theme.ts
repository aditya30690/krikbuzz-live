import { useEffect, useState, useSyncExternalStore } from 'react'

export type ThemeChoice = 'system' | 'light' | 'dark'
const KEY = 'kb.theme'
const media = () => window.matchMedia('(prefers-color-scheme: dark)')

function apply(choice: ThemeChoice) {
  const dark = choice === 'dark' || (choice === 'system' && media().matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#0b0f16' : '#f4f2ed')
}

export function initTheme() {
  apply((localStorage.getItem(KEY) as ThemeChoice) || 'system')
}

const themeSubs = new Set<() => void>()
const readChoice = () => (localStorage.getItem(KEY) as ThemeChoice) || 'system'

/** Shared across components: the header menu and the profile page stay in step. */
export function useTheme() {
  const choice = useSyncExternalStore((fn) => {
    themeSubs.add(fn)
    return () => themeSubs.delete(fn)
  }, readChoice)
  useEffect(() => {
    if (choice !== 'system') return
    const m = media()
    const on = () => apply('system')
    m.addEventListener('change', on)
    return () => m.removeEventListener('change', on)
  }, [choice])
  const set = (c: ThemeChoice) => {
    localStorage.setItem(KEY, c)
    apply(c)
    themeSubs.forEach((f) => f())
  }
  return [choice, set] as const
}

export function useReducedMotion() {
  const q = '(prefers-reduced-motion: reduce)'
  const [reduced, set] = useState(() => window.matchMedia(q).matches)
  useEffect(() => {
    const m = window.matchMedia(q)
    const on = () => set(m.matches)
    m.addEventListener('change', on)
    return () => m.removeEventListener('change', on)
  }, [])
  return reduced
}
