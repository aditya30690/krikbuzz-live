import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { api } from './api'
import type { Ball } from './cricket'
import { openLiveFeed, type FeedStatus } from './liveFeed'

export const MATCH_ID = 'demo'
const KEEP = 1200 // balls kept in memory: the current and previous game
const SNAP_KEY = 'kb.scorecard.v1' // offline scorecard: real balls of the current game only
type Snapshot = { savedAt: number; match: MatchSnapshot; balls: Ball[] }

function readSnapshot(): Snapshot | null {
  try {
    const s = JSON.parse(localStorage.getItem(SNAP_KEY) ?? 'null') as Snapshot | null
    return s?.balls?.length && s.match ? s : null
  } catch {
    return null
  }
}
function writeSnapshot(match: MatchSnapshot | null, balls: Ball[]) {
  const last = balls[balls.length - 1]
  if (!match || !last) return
  try {
    const game = balls.filter((b) => b.game === last.game)
    localStorage.setItem(SNAP_KEY, JSON.stringify({ savedAt: Date.now(), match, balls: game }))
  } catch {
    /* storage full or blocked: offline view simply unavailable */
  }
}

export type MatchSnapshot = {
  id: string
  title: string
  lastSeq: number
  game: number
  innings: number
  status: 'live' | 'finished'
  result: string | null
  battingTeam: { name: string; short: string }
  bowlingTeam: { name: string; short: string }
  target: number | null
  requiredRate: number | null
}
export type LiveEvent = { type: string; [k: string]: unknown }

type LiveState = {
  match: MatchSnapshot | null
  balls: Ball[]
  status: FeedStatus
  loading: boolean
  loadError: string | null
  /** Seconds until the next automatic retry after a failed load, or null. */
  retryIn: number | null
  /** Set when showing the scorecard saved on this device (server unreachable): its save time. */
  savedAt: number | null
  retry: () => void
  teamName: (short: string) => string
  otherTeam: (short: string) => string
  subscribe: (fn: (e: LiveEvent) => void) => () => void
  fx: Ball | null
}

const Ctx = createContext<LiveState | null>(null)

export function LiveProvider({ children }: { children: ReactNode }) {
  const [match, setMatch] = useState<MatchSnapshot | null>(null)
  const [balls, setBalls] = useState<Ball[]>([])
  const [status, setStatus] = useState<FeedStatus>('connecting')
  const [loadError, setLoadError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [fx, setFx] = useState<Ball | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [retryIn, setRetryIn] = useState<number | null>(null)
  const [savedAt, setSavedAt] = useState<number | null>(null)
  const latest = useRef<{ match: MatchSnapshot | null; balls: Ball[] }>({ match: null, balls: [] })
  const failures = useRef(0)
  const subs = useRef(new Set<(e: LiveEvent) => void>())
  const liveRef = useRef(false)

  const refreshMatch = useCallback(() => {
    api<{ match: MatchSnapshot }>(`/api/matches/${MATCH_ID}`)
      .then((r) => setMatch(r.match))
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    let feed: ReturnType<typeof openLiveFeed> | null = null
    let cancelled = false
    let timer: number | undefined
    let countdown: number | undefined
    if (!failures.current) {
      setLoading(true)
      setLoadError(null)
    }
    Promise.all([
      api<{ match: MatchSnapshot }>(`/api/matches/${MATCH_ID}`),
      api<{ balls: Ball[]; lastSeq: number }>(`/api/matches/${MATCH_ID}/balls?limit=800`),
    ])
      .then(([m, b]) => {
        if (cancelled) return
        failures.current = 0
        setRetryIn(null)
        setLoadError(null)
        setSavedAt(null)
        setMatch(m.match)
        setBalls(b.balls)
        setLoading(false)
        const since = b.balls.length ? b.balls[b.balls.length - 1].seq : b.lastSeq
        feed = openLiveFeed({
          matchId: MATCH_ID,
          since,
          onStatus: (s) => {
            // A reconnect after a long gap may have crossed an innings: refresh team names.
            if (s === 'live' && !liveRef.current) refreshMatch()
            liveRef.current = s === 'live'
            setStatus(s)
          },
          onBall: (ball) => {
            setBalls((prev) => (prev.length >= KEEP ? [...prev.slice(-KEEP + 1), ball] : [...prev, ball]))
            if (ball.marker === 'innings_end' || ball.marker === 'match_end') refreshMatch()
            // Broadcast effects only for balls that are genuinely live, not replays.
            if (ball.event && liveRef.current && (!ball.ts || Date.now() - ball.ts < 8000)) setFx(ball)
          },
          onEvent: (e) => subs.current.forEach((fn) => fn(e as LiveEvent)),
        })
      })
      .catch((e: Error) => {
        if (cancelled) return
        // Server restarting or the database waking up: keep retrying with backoff.
        const wait = Math.min(30, 2 ** failures.current++ * 2)
        // Nothing on screen yet: fall back to the scorecard this device saved earlier,
        // labelled with its time. Never presented as live.
        const snap = latest.current.balls.length ? null : readSnapshot()
        if (snap) {
          setMatch(snap.match)
          setBalls(snap.balls)
          setSavedAt(snap.savedAt)
        }
        setLoading(false)
        setLoadError(e.message)
        setStatus('offline')
        setRetryIn(wait)
        countdown = window.setInterval(() => setRetryIn((s) => (s && s > 1 ? s - 1 : s)), 1000)
        timer = window.setTimeout(() => setAttempt((a) => a + 1), wait * 1000)
      })
    const onOnline = () => {
      if (!feed) setAttempt((a) => a + 1)
    }
    window.addEventListener('online', onOnline)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
      window.clearInterval(countdown)
      window.removeEventListener('online', onOnline)
      feed?.close()
    }
  }, [attempt, refreshMatch])

  // Save the scorecard every 15 s while live, and when the page is hidden or closed.
  useEffect(() => {
    latest.current = { match, balls }
  }, [match, balls])
  const lastSave = useRef(0)
  useEffect(() => {
    if (status !== 'live' || savedAt || Date.now() - lastSave.current < 15_000) return
    lastSave.current = Date.now()
    writeSnapshot(match, balls)
  }, [balls, match, status, savedAt])
  useEffect(() => {
    const save = () => {
      if (document.visibilityState === 'hidden' && liveRef.current) writeSnapshot(latest.current.match, latest.current.balls)
    }
    document.addEventListener('visibilitychange', save)
    window.addEventListener('pagehide', save)
    return () => {
      document.removeEventListener('visibilitychange', save)
      window.removeEventListener('pagehide', save)
    }
  }, [])

  const subscribe = useCallback((fn: (e: LiveEvent) => void) => {
    subs.current.add(fn)
    return () => {
      subs.current.delete(fn)
    }
  }, [])

  const value = useMemo<LiveState>(() => {
    const names: Record<string, string> = {}
    if (match) {
      names[match.battingTeam.short] = match.battingTeam.name
      names[match.bowlingTeam.short] = match.bowlingTeam.name
    }
    const codes = Object.keys(names)
    return {
      match,
      balls,
      status,
      loading,
      loadError,
      retryIn,
      savedAt,
      retry: () => setAttempt((a) => a + 1),
      teamName: (s) => names[s] ?? s,
      otherTeam: (s) => codes.find((c) => c !== s) ?? '',
      subscribe,
      fx,
    }
  }, [match, balls, status, loading, loadError, retryIn, savedAt, fx, subscribe])

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useLive() {
  const v = useContext(Ctx)
  if (!v) throw new Error('useLive outside LiveProvider')
  return v
}

/** Load a REST resource that must recover by itself: retries with backoff after a failure
 *  (2, 4, 8, 16, then every 30 s), and reloads when the live feed reconnects, the browser comes
 *  back online or the tab becomes visible after an error. Data already shown is kept; `error` is
 *  set only while nothing could be loaded yet. `path` null = do not load (e.g. signed out). */
export function useResource<T>(path: string | null, onData: (d: T) => void) {
  const { status } = useLive()
  const [error, setError] = useState<string | null>(null)
  const [loaded, setLoaded] = useState(false)
  const [tick, setTick] = useState(0)
  const fails = useRef(0)
  const cb = useRef(onData)
  useEffect(() => {
    cb.current = onData
  })
  const retry = useCallback(() => setTick((t) => t + 1), [])
  useEffect(() => {
    if (!path) return
    const ctl = new AbortController()
    let timer = 0
    api<T>(path, { signal: ctl.signal })
      .then((d) => {
        fails.current = 0
        setError(null)
        setLoaded(true)
        cb.current(d)
      })
      .catch((e: Error) => {
        if (e.name === 'AbortError') return
        fails.current += 1
        setError(e.message)
        timer = window.setTimeout(retry, Math.min(30_000, 1000 * 2 ** fails.current))
      })
    return () => {
      ctl.abort()
      clearTimeout(timer)
    }
  }, [path, tick, retry])
  // A reconnect after an outage may have missed events: reload once the feed is live again.
  const wasDown = useRef(false)
  useEffect(() => {
    if (status === 'reconnecting' || status === 'offline') wasDown.current = true
    else if (status === 'live' && wasDown.current) {
      wasDown.current = false
      retry()
    }
  }, [status, retry])
  useEffect(() => {
    if (!error) return
    const again = () => document.visibilityState === 'visible' && retry()
    window.addEventListener('online', again)
    document.addEventListener('visibilitychange', again)
    return () => {
      window.removeEventListener('online', again)
      document.removeEventListener('visibilitychange', again)
    }
  }, [error, retry])
  return { error: loaded ? null : error, loaded, retry }
}

/** Subscribe to non-ball WebSocket events (chat, leaderboard, summary). */
export function useLiveEvent(type: string, fn: (e: LiveEvent) => void) {
  const { subscribe } = useLive()
  const ref = useRef(fn)
  useEffect(() => {
    ref.current = fn
  })
  useEffect(() => subscribe((e) => e.type === type && ref.current(e)), [subscribe, type])
}
