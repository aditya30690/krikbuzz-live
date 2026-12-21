// Live ball feed with automatic reconnection and missed-ball recovery.
//
// - Connects to /ws?matchId=..&since=<last seq seen>; the server replays everything missed
//   in order, then streams live.
// - Drops duplicates (seq <= last) and, if a jump is ever seen, fetches the gap from
//   GET /api/matches/:id/balls?since= before applying the newer ball.
// - Reconnects with exponential backoff + jitter; also reconnects when the tab comes back
//   online or visible, and if the socket goes silent longer than expected.

export type Ball = {
  type: 'ball'
  seq: number
  matchId: string
  game: number
  innings: number
  over: number
  ball: number
  label: string
  runs: number
  event: 'FOUR' | 'SIX' | 'WICKET' | null
  marker: string | null
  battingTeam: string
  batter: { id: number; name: string }
  bowler: { id: number; name: string }
  score: { runs: number; wickets: number; overs: string; runRate: number }
  [k: string]: unknown
}

export type FeedStatus = 'connecting' | 'live' | 'reconnecting' | 'offline'

type Options = {
  matchId: string
  since?: number
  onBall: (b: Ball) => void
  onEvent?: (m: Record<string, unknown>) => void
  onStatus?: (s: FeedStatus) => void
}

const SILENCE_MS = 10_000 // > 3 balls without any message: assume a dead connection

export function openLiveFeed({ matchId, since, onBall, onEvent, onStatus }: Options) {
  let last = since ?? -1
  let ws: WebSocket | null = null
  let attempt = 0
  let closed = false
  let retryTimer: number | undefined
  let silenceTimer: number | undefined
  let chain = Promise.resolve() // keeps gap fills and live balls strictly ordered

  const setStatus = (s: FeedStatus) => onStatus?.(s)

  const apply = (b: Ball) => {
    if (b.seq <= last) return
    last = b.seq
    onBall(b)
  }

  async function fillGap(upTo: number) {
    while (last < upTo - 1) {
      const r = await fetch(`/api/matches/${encodeURIComponent(matchId)}/balls?since=${last}`)
      if (!r.ok) throw new Error(`gap fill failed: ${r.status}`)
      const { balls } = (await r.json()) as { balls: Ball[] }
      const before = last
      for (const b of balls) if (b.seq < upTo) apply(b)
      if (last === before) break
    }
  }

  function armSilence() {
    window.clearTimeout(silenceTimer)
    silenceTimer = window.setTimeout(() => ws?.close(), SILENCE_MS)
  }

  function connect() {
    if (closed) return
    window.clearTimeout(retryTimer)
    setStatus(attempt ? 'reconnecting' : 'connecting')
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    const q = new URLSearchParams({ matchId })
    if (last >= 0) q.set('since', String(last))
    ws = new WebSocket(`${proto}://${location.host}/ws?${q}`)
    ws.onopen = armSilence
    ws.onmessage = (ev) => {
      armSilence()
      const m = JSON.parse(ev.data as string) as Record<string, unknown>
      if (m.type === 'hello' && last < 0) last = m.lastSeq as number
      if (m.type === 'live') {
        attempt = 0
        setStatus('live')
      }
      if (m.type === 'ball') {
        const b = m as Ball
        chain = chain
          .then(() => (b.seq > last + 1 && last >= 0 ? fillGap(b.seq) : undefined))
          .then(() => apply(b))
          .catch(() => ws?.close()) // reconnect with since: the server replays
      } else onEvent?.(m)
    }
    ws.onclose = (ev) => {
      window.clearTimeout(silenceTimer)
      if (closed) return
      if (ev.code === 4404 || ev.code === 4400) return setStatus('offline') // not retryable
      setStatus(navigator.onLine ? 'reconnecting' : 'offline')
      const delay = Math.min(15_000, 500 * 2 ** attempt++) * (0.5 + Math.random() / 2)
      retryTimer = window.setTimeout(connect, delay)
    }
  }

  const wake = () => {
    if (ws && ws.readyState <= WebSocket.OPEN) return
    attempt = 0
    connect()
  }
  window.addEventListener('online', wake)
  document.addEventListener('visibilitychange', wake)
  connect()

  return {
    lastSeq: () => last,
    close() {
      closed = true
      window.clearTimeout(retryTimer)
      window.clearTimeout(silenceTimer)
      window.removeEventListener('online', wake)
      document.removeEventListener('visibilitychange', wake)
      ws?.close()
    },
  }
}
