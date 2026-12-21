import { useEffect, useState } from 'react'

type Health = 'checking' | 'ok' | 'down'

// Phase 1 shell: proves the frontend can reach the API through the same origin.
// The cinematic landing and live arena arrive in Phase 7.
export default function App() {
  const [health, setHealth] = useState<Health>('checking')

  useEffect(() => {
    const ctrl = new AbortController()
    fetch('/api/health', { signal: ctrl.signal })
      .then((r) => r.json())
      .then((d: { status?: string }) => setHealth(d.status === 'ok' ? 'ok' : 'down'))
      .catch((e: unknown) => {
        if ((e as Error).name !== 'AbortError') setHealth('down')
      })
    return () => ctrl.abort()
  }, [])

  return (
    <main className="shell">
      <p className="eyebrow">Real-time cricket match centre</p>
      <h1>Krikbuzz Live</h1>
      <p role="status" aria-live="polite">
        API: <strong data-state={health}>{health}</strong>
      </p>
    </main>
  )
}
