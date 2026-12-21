import { useEffect, useState } from 'react'
import { openLiveFeed, type Ball, type FeedStatus } from './lib/liveFeed'

// Interim shell (Phase 4): proves the live feed end to end.
// The cinematic landing and broadcast arena replace this in Phase 7.
export default function App() {
  const [status, setStatus] = useState<FeedStatus>('connecting')
  const [recent, setRecent] = useState<Ball[]>([])

  useEffect(() => {
    const feed = openLiveFeed({
      matchId: 'demo',
      onStatus: setStatus,
      onBall: (b) => setRecent((r) => [b, ...r].slice(0, 6)),
    })
    return () => feed.close()
  }, [])

  const last = recent[0]
  return (
    <main className="shell">
      <p className="eyebrow">Real-time cricket match centre</p>
      <h1>Krikbuzz Live</h1>
      <p role="status" aria-live="polite">
        Feed: <strong data-state={status === 'live' ? 'ok' : 'down'}>{status}</strong>
        {last && (
          <>
            {' · '}
            {last.battingTeam} {last.score.runs}/{last.score.wickets} ({last.score.overs}) · RR{' '}
            {last.score.runRate}
          </>
        )}
      </p>
      <ol className="balls" aria-label="Recent deliveries">
        {recent.map((b) => (
          <li key={b.seq} data-event={b.event ?? undefined}>
            <span>{b.label}</span> {b.bowler.name} to {b.batter.name}: <b>{b.event ?? b.runs}</b>
          </li>
        ))}
      </ol>
    </main>
  )
}
