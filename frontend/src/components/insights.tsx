// Live Arena insight cards. Every number comes from the recorded ball-by-ball data in memory
// (the server's cumulative score on each ball, or the scorecard built from those balls).
import { useMemo } from 'react'
import { ballChip, oversStr, type Ball } from '../lib/cricket'
import { useLive } from '../lib/live'
import { useCurrentGame } from './arena'
import { Crest, teamColor } from './brand'

type Result = { game: number; text: string; winner: string | null; first: Ball; second: Ball }

// Previous game's result, from the server's own running score on its two innings-end balls.
function previousResult(balls: Ball[], current: number, name: (t: string) => string): Result | null {
  const g = current - 1
  const first = balls.find((b) => b.game === g && b.innings === 1 && (b.marker === 'innings_end' || b.marker === 'match_end'))
  const second = balls.find((b) => b.game === g && b.innings === 2 && b.marker === 'match_end')
  if (!first || !second) return null
  const a = first.score.runs
  const c = second.score.runs
  if (c > a) return { game: g, first, second, winner: second.battingTeam, text: `${name(second.battingTeam)} won by ${10 - second.score.wickets} wickets` }
  if (c < a) return { game: g, first, second, winner: first.battingTeam, text: `${name(first.battingTeam)} won by ${a - c} runs` }
  return { game: g, first, second, winner: null, text: 'Match tied' }
}

function Card({ title, accent, children }: { title: string; accent: string; children: React.ReactNode }) {
  return (
    <section className="surface pad insight" style={{ ['--accent' as string]: accent }}>
      <div className="section-title">
        <h2>{title}</h2>
      </div>
      {children}
    </section>
  )
}

export function Insights() {
  const g = useCurrentGame()
  const { balls, teamName, loading } = useLive()
  const data = useMemo(() => {
    if (!g) return null
    const { cur, last } = g
    const recentOvers = cur.overs.slice(-3)
    const recentBalls = recentOvers.reduce((n, o) => n + o.balls.filter((b) => b.legal).length, 0)
    const recentRuns = recentOvers.reduce((n, o) => n + o.runs, 0)
    const rrAll = cur.legal ? (cur.runs * 6) / cur.legal : 0
    const rrRecent = recentBalls ? (recentRuns * 6) / recentBalls : 0
    // Completed stands, from the fall-of-wickets record; the current one from the scorecard.
    const stands = cur.fow.map((f, i) => ({ wkt: i + 1, runs: f.runs - (i ? cur.fow[i - 1].runs : 0) }))
    const best = stands.reduce<{ wkt: number; runs: number } | null>((m, s) => (!m || s.runs > m.runs ? s : m), null)
    const gameBalls = balls.filter((b) => b.game === last.game)
    const bat = [...(g.first?.bat ?? []).map((p) => ({ ...p, team: g.first!.team })), ...(g.second?.bat ?? []).map((p) => ({ ...p, team: g.second!.team }))]
      .filter((p) => p.balls > 0)
      .sort((x, y) => y.runs - x.runs || x.balls - y.balls)
      .slice(0, 3)
    const bowl = [
      ...(g.first?.bowl ?? []).map((p) => ({ ...p, team: g.second?.team ?? '' })),
      ...(g.second?.bowl ?? []).map((p) => ({ ...p, team: g.first?.team ?? '' })),
    ]
      .filter((p) => p.legal > 0)
      .sort((x, y) => y.wkts - x.wkts || x.runs / x.legal - y.runs / y.legal)
      .slice(0, 3)
    return {
      cur,
      rrAll,
      rrRecent,
      recentOvers,
      best,
      bat,
      bowl,
      wickets: gameBalls.filter((b) => b.wicket).slice(-4).reverse(),
      boundaries: gameBalls.filter((b) => b.event === 'FOUR' || b.event === 'SIX').slice(-5).reverse(),
      fours: gameBalls.filter((b) => b.event === 'FOUR').length,
      sixes: gameBalls.filter((b) => b.event === 'SIX').length,
      prev: previousResult(balls, last.game, teamName),
    }
  }, [g, balls, teamName])

  if (loading) return <div className="insights" aria-busy="true">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton insight-skel" />)}</div>
  if (!data) return null
  const { cur, rrAll, rrRecent, recentOvers, best, bat, bowl, wickets, boundaries, fours, sixes, prev } = data
  const diff = rrRecent - rrAll
  const trend = recentOvers.length < 2 ? 'Settling in' : diff > 1.5 ? 'Accelerating' : diff < -1.5 ? 'Slowing down' : 'Steady'
  const maxOver = Math.max(6, ...cur.overs.slice(-6).map((o) => o.runs))

  return (
    <div className="insights">
      <Card title="Momentum" accent={teamColor(cur.team)}>
        <div className="momentum">
          <div>
            <span className={`trend ${diff > 1.5 ? 'up' : diff < -1.5 ? 'down' : ''}`}>{trend}</span>
            <div className="mono muted small">
              Last {recentOvers.length} ov {rrRecent.toFixed(2)} · innings {rrAll.toFixed(2)} rpo
            </div>
          </div>
          <div className="bars" aria-label="Runs in the last six overs">
            {cur.overs.slice(-6).map((o) => (
              <span key={o.over} title={`Over ${o.over + 1}: ${o.runs} runs${o.wkts ? `, ${o.wkts} wkt` : ''}`}>
                <i style={{ height: `${Math.max(6, (o.runs / maxOver) * 100)}%`, background: o.wkts ? 'var(--red)' : teamColor(cur.team) }} />
                <small>{o.over + 1}</small>
              </span>
            ))}
          </div>
        </div>
        <div className="kv-row">
          <div>
            <span>Partnership</span>
            <b>
              {cur.partnership.runs} <small className="muted">({cur.partnership.balls})</small>
            </b>
          </div>
          <div>
            <span>Best stand</span>
            <b>{best ? `${best.runs} · wkt ${best.wkt}` : '—'}</b>
          </div>
          <div>
            <span>Boundaries</span>
            <b>
              {fours}×4 · {sixes}×6
            </b>
          </div>
        </div>
      </Card>

      <Card title="Top performers" accent="var(--gold)">
        <div className="perf">
          <div>
            <span className="mono muted small">Batting · this game</span>
            {bat.length ? (
              bat.map((p) => (
                <div className="perf-row" key={`b${p.team}-${p.id}`}>
                  <Crest team={p.team} size={22} />
                  <span className="nm">{p.name}</span>
                  <b>
                    {p.runs}
                    <small className="muted">({p.balls})</small>
                  </b>
                  <small className="muted">SR {((p.runs * 100) / p.balls).toFixed(0)}</small>
                </div>
              ))
            ) : (
              <p className="muted small">No runs yet.</p>
            )}
          </div>
          <div>
            <span className="mono muted small">Bowling · this game</span>
            {bowl.length ? (
              bowl.map((p) => (
                <div className="perf-row" key={`w${p.team}-${p.id}`}>
                  <Crest team={p.team} size={22} />
                  <span className="nm">{p.name}</span>
                  <b>
                    {p.wkts}/{p.runs}
                  </b>
                  <small className="muted">{oversStr(p.legal)} ov</small>
                </div>
              ))
            ) : (
              <p className="muted small">No overs yet.</p>
            )}
          </div>
        </div>
      </Card>

      <Card title="Recent wickets" accent="var(--red)">
        {wickets.length ? (
          <ul className="mini-list">
            {wickets.map((b) => (
              <li key={b.seq}>
                <span className="chip" data-k="w">
                  W
                </span>
                <span className="nm">
                  <b>{b.wicket!.playerOut.name}</b>
                  <small className="muted">
                    {b.wicket!.kind} · b {b.bowler.name}
                  </small>
                </span>
                <span className="mono small">
                  {b.score.runs}/{b.score.wickets}
                  <small className="muted"> {b.label}</small>
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted small">No wickets yet this game.</p>
        )}
      </Card>

      <Card title={prev ? 'Boundaries · last result' : 'Latest boundaries'} accent="var(--blue)">
        {boundaries.length ? (
          <ul className="mini-list">
            {boundaries.slice(0, prev ? 3 : 5).map((b) => {
              const c = ballChip(b)
              return (
                <li key={b.seq}>
                  <span className="chip" data-k={c.kind}>
                    {c.text}
                  </span>
                  <span className="nm">
                    <b>{b.batter.name}</b>
                    <small className="muted">off {b.bowler.name}</small>
                  </span>
                  <span className="mono small muted">{b.label}</span>
                </li>
              )
            })}
          </ul>
        ) : (
          <p className="muted small">No boundaries yet this game.</p>
        )}
        {prev ? (
          <div className="prev-result">
            <span className="mono muted small">Game {prev.game} result</span>
            <b>{prev.text}</b>
            <span className="mono small">
              {prev.first.battingTeam} {prev.first.score.runs}/{prev.first.score.wickets} ({prev.first.score.overs}) · {prev.second.battingTeam} {prev.second.score.runs}/
              {prev.second.score.wickets} ({prev.second.score.overs})
            </span>
          </div>
        ) : null}
      </Card>
    </div>
  )
}
