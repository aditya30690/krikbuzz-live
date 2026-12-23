import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { api } from '../lib/api'
import { ballChip, game, oversStr, rate, type Ball, type Innings } from '../lib/cricket'
import { MATCH_ID, useLive, useLiveEvent } from '../lib/live'
import { FX_LEVELS, useCelebrations, type FxLevel } from '../lib/prefs'
import { useReducedMotion } from '../lib/theme'
import { Crest, Icon, teamColor } from './brand'
import { StateView, StatusDot } from './ui'

export function useCurrentGame() {
  const { balls } = useLive()
  return useMemo(() => {
    const last = balls[balls.length - 1] ?? null
    if (!last) return null
    const g = game(balls, last.game)
    const cur = (last.innings === 2 ? g.second : g.first)!
    return { last, ...g, cur }
  }, [balls])
}

function Chip({ b }: { b: Ball }) {
  const c = ballChip(b)
  return (
    <span className="chip" data-k={c.kind} title={`${b.label}: ${describe(b)}`}>
      {c.text}
    </span>
  )
}

export function describe(b: Ball) {
  const out = b.wicket ? `OUT, ${b.wicket.kind} (${b.wicket.playerOut.name})` : b.event ?? (b.extras ? `${b.extras.type} (${b.runs})` : b.runs ? `${b.runs} run${b.runs > 1 ? 's' : ''}` : 'no run')
  return `${b.bowler.name} to ${b.batter.name}, ${out}`
}

// ------------------------------------------------------------------ scoreboard
export function Scoreboard({ compact = false }: { compact?: boolean }) {
  const { loading, loadError, retry, retryIn, teamName, otherTeam, match, status } = useLive()
  const [fxLevel, setFxLevel] = useCelebrations()
  // Celebrations run only on the main Live Arena scoreboard, never on the compact one.
  const { show, pulse } = useCelebration(compact ? 'off' : fxLevel)
  const g = useCurrentGame()
  const bg = <div className="bg" style={{ backgroundImage: 'url(/img/stadium.webp)' }} aria-hidden="true" />
  if (loading)
    return (
      <section className="scoreboard" aria-busy="true" aria-label="Loading live scoreboard">
        {bg}
        <div className="sb-inner">
          <div>
            <div className="skeleton" style={{ height: 18, width: 180, opacity: 0.25 }} />
            <div className="skeleton" style={{ height: 90, width: 'min(320px, 80%)', marginTop: 16, opacity: 0.25 }} />
          </div>
        </div>
      </section>
    )
  if (loadError && !g)
    return (
      <section className="scoreboard">
        {bg}
        <StateView
          kind="error"
          title="Connecting to the match server"
          action={
            <button className="pill sm" onClick={retry}>
              Retry now
            </button>
          }
        >
          {retryIn ? `The server didn't answer (${loadError}). Retrying automatically in ${retryIn}s.` : loadError}
        </StateView>
      </section>
    )
  if (!g)
    return (
      <section className="scoreboard">
        {bg}
        <StateView kind="empty" title="First ball coming up">
          The match is about to start.
        </StateView>
      </section>
    )
  const { last, cur, first, target } = g
  const bat = cur.bat.filter((p) => (p.id === last.batter.id || p.id === last.nonStriker.id) && !p.out)
  const bowler = cur.bowl.find((p) => p.id === last.bowler.id)
  const overBalls = cur.overs[cur.overs.length - 1]?.balls ?? []
  const finished = last.marker === 'match_end'
  const need = target != null && last.innings === 2 ? target - cur.runs : null
  const left = 120 - cur.legal
  const opp = otherTeam(cur.team)
  return (
    <section className="scoreboard" aria-label="Live scoreboard" style={{ ['--team' as string]: teamColor(cur.team) }}>
      {bg}
      {show ? <Celebration ball={show.ball} level={show.level} /> : null}
      <div className="sb-inner">
        <div className="sb-top">
          <div className="wrap-row">
            <span className="glass-chip">
              <StatusDot />
            </span>
            <span className="glass-chip">
              Game {last.game} · Inns {last.innings}
            </span>
            <span className="glass-chip demo" title="Fictional teams, simulated ball by ball around the clock">
              Simulated demo
            </span>
            {last.freeHit ? <span className="glass-chip gold">Free hit</span> : null}
            {pulse ? (
              <span className="glass-chip fx-pulse" data-k={pulse.event} key={pulse.seq} role="status">
                {pulse.event === 'WICKET' ? `Wicket · ${pulse.wicket?.playerOut.name ?? ''}` : `${pulse.event} · ${pulse.batter.name}`}
              </span>
            ) : null}
          </div>
          {compact ? null : (
            <button
              className="glass-btn"
              onClick={() => setFxLevel(FX_LEVELS[(FX_LEVELS.indexOf(fxLevel) + 1) % FX_LEVELS.length])}
              title="Celebrations for FOUR, SIX and WICKET: full-screen, in the scoreboard, or off"
              aria-label={`Celebrations: ${fxLevel}. Change`}
            >
              <Icon name="spark" size={14} /> Effects {fxLevel}
            </button>
          )}
        </div>
        <div style={{ display: 'grid', gap: 14, alignContent: 'start' }}>
          <div className="teams-line">
            <Crest team={cur.team} size={compact ? 34 : 44} />
            <div style={{ minWidth: 0 }}>
              <div className="tn">{teamName(cur.team)}</div>
              <div className="vs">
                batting v {teamName(opp)} {status !== 'live' ? '· feed paused' : ''}
              </div>
            </div>
          </div>
          <div className="score-big" key={cur.runs} aria-live="off">
            <span>
              {cur.runs}/{cur.wkts}
            </span>
            <small>{oversStr(cur.legal)} ov</small>
          </div>
          {need != null && !finished && target ? (
            <div className="chase">
              <div className="row between mono" style={{ fontSize: 11 }}>
                <span>
                  Need {Math.max(0, need)} off {left}
                </span>
                <span>Target {target}</span>
              </div>
              <div className="chase-bar" role="progressbar" aria-label="Chase progress" aria-valuemin={0} aria-valuemax={target} aria-valuenow={cur.runs}>
                <i style={{ width: `${Math.min(100, (cur.runs / target) * 100)}%` }} />
              </div>
            </div>
          ) : null}
          <div className="kv">
            <div>
              <span>Run rate</span>
              <b>{rate(cur.runs, cur.legal).toFixed(2)}</b>
            </div>
            {need != null && !finished ? (
              <div>
                <span>Req. rate</span>
                <b>{left > 0 ? ((Math.max(0, need) * 6) / left).toFixed(2) : '—'}</b>
              </div>
            ) : (
              <div>
                <span>Projected</span>
                <b>{cur.legal ? Math.round(cur.runs + rate(cur.runs, cur.legal) * (left / 6)) : '—'}</b>
              </div>
            )}
            <div>
              <span>Partnership</span>
              <b>
                {cur.partnership.runs}
                <small style={{ fontSize: 12, opacity: 0.7 }}> ({cur.partnership.balls})</small>
              </b>
            </div>
            {last.innings === 2 && first ? (
              <div>
                <span>{first.team} inns</span>
                <b>
                  {first.runs}/{first.wkts}
                </b>
              </div>
            ) : (
              <div>
                <span>Boundaries</span>
                <b>
                  {cur.mix.fours}×4 {cur.mix.sixes}×6
                </b>
              </div>
            )}
          </div>
          {finished ? (
            <div className="glass-chip gold" style={{ whiteSpace: 'normal', lineHeight: 1.4 }}>
              Result: {last.result ?? match?.result ?? 'Match complete'} · next game starts in moments
            </div>
          ) : null}
        </div>
        {compact ? null : (
          <div className="crease">
            {bat.map((p) => (
              <div className="crease-row" key={p.id}>
                <span className="name">
                  {p.name}
                  {p.id === last.batter.id ? ' *' : ''}
                </span>
                <span className="fig">
                  {p.runs} <small style={{ opacity: 0.65 }}>({p.balls})</small>
                </span>
              </div>
            ))}
            {bowler ? (
              <div className="crease-row">
                <span className="name">
                  <span className="mono" style={{ opacity: 0.65 }}>
                    Bowling{' '}
                  </span>
                  {bowler.name}
                </span>
                <span className="fig">
                  {bowler.wkts}-{bowler.runs} <small style={{ opacity: 0.65 }}>({oversStr(bowler.legal)})</small>
                </span>
              </div>
            ) : null}
            <span className="mono" style={{ opacity: 0.7, marginTop: 4 }}>
              This over · {last.over + 1}
            </span>
            <div className="chips" aria-label={`This over: ${overBalls.map((b) => ballChip(b).text).join(' ')}`}>
              {overBalls.map((b) => (
                <Chip key={b.seq} b={b} />
              ))}
            </div>
          </div>
        )}
      </div>
    </section>
  )
}

// ------------------------------------------------------------------ commentary
export function Commentary({ limit = 36 }: { limit?: number }) {
  const { balls, loading } = useLive()
  const items = balls.slice(-limit).reverse()
  if (loading) return <div className="skeleton" style={{ height: 300 }} />
  if (!items.length) return <StateView kind="empty" title="No deliveries yet" />
  return (
    <ol className="feed" aria-label="Ball-by-ball commentary, newest first">
      {items.map((b) => (
        <FeedRow key={b.seq} b={b} />
      ))}
    </ol>
  )
}

function FeedRow({ b }: { b: Ball }) {
  const c = b.commentary
  const endOver = b.marker === 'over_end' || b.marker === 'innings_end' || b.marker === 'match_end'
  return (
    <>
      {endOver ? (
        <li className="over-break mono">
          {b.marker === 'over_end' ? `End of over ${b.over + 1}` : b.marker === 'innings_end' ? 'Innings complete' : `Match complete${b.result ? ` · ${b.result}` : ''}`} · {b.battingTeam} {b.score.runs}/
          {b.score.wickets}
        </li>
      ) : null}
      <li>
        <span className="over tabular">{b.label}</span>
        <Chip b={b} />
        <div>
          <p>{c?.text ?? describe(b)}</p>
          <div className="meta mono">
            <span>
              {b.bowler.name.split(' ').pop()} → {b.batter.name.split(' ').pop()}
            </span>
            {c ? (
              <span className={`badge${c.source === 'ai' ? ' ai' : ''}`} title={c.source === 'ai' ? 'Written by AI from this ball’s data' : 'Deterministic template (AI unavailable)'}>
                {c.source === 'ai' ? 'AI' : 'Template'}
              </span>
            ) : (
              <span className="badge" title="Plain description generated from the ball data">
                Data
              </span>
            )}
          </div>
        </div>
      </li>
    </>
  )
}

// ------------------------------------------------------------------ charts
type Tip = { x: number; y: number; text: string } | null

export function WormChart({ inns }: { inns: (Innings | null)[] }) {
  const [tip, setTip] = useState<Tip>(null)
  const W = 640
  const H = 260
  const P = { l: 36, r: 12, t: 12, b: 26 }
  const series = inns.filter(Boolean) as Innings[]
  const maxR = Math.max(60, ...series.map((i) => i.runs)) * 1.08
  const x = (o: number) => P.l + (o / 20) * (W - P.l - P.r)
  const y = (r: number) => H - P.b - (r / maxR) * (H - P.t - P.b)
  const pts = (i: Innings) => {
    let c = 0
    const out: [number, number, number][] = [[0, 0, 0]]
    for (const o of i.overs) {
      c += o.runs
      out.push([o.over + 1, c, o.wkts])
    }
    return out
  }
  if (!series.length) return <StateView kind="empty" title="No overs yet" />
  return (
    <div style={{ position: 'relative' }}>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Worm chart: ${series.map((i) => `${i.team} ${i.runs} for ${i.wkts} in ${oversStr(i.legal)} overs`).join('; ')}`}>
        {[0, 0.25, 0.5, 0.75, 1].map((f) => (
          <g key={f}>
            <line className="grid" x1={P.l} x2={W - P.r} y1={y(maxR * f)} y2={y(maxR * f)} />
            <text x={P.l - 6} y={y(maxR * f) + 3} textAnchor="end">
              {Math.round(maxR * f)}
            </text>
          </g>
        ))}
        {[0, 5, 10, 15, 20].map((o) => (
          <text key={o} x={x(o)} y={H - 8} textAnchor="middle">
            {o}
          </text>
        ))}
        {series.map((i) => {
          const p = pts(i)
          return (
            <g key={i.no}>
              <polyline fill="none" stroke={teamColor(i.team)} strokeWidth="3" strokeLinejoin="round" points={p.map(([o, r]) => `${x(o)},${y(r)}`).join(' ')} />
              {p.map(([o, r, w]) =>
                w ? (
                  <circle key={o} cx={x(o)} cy={y(r)} r={3 + w} fill="var(--panel)" stroke={teamColor(i.team)} strokeWidth="2" />
                ) : null,
              )}
              {p.slice(1).map(([o, r, w]) => (
                <rect
                  key={`h${o}`}
                  x={x(o) - 8}
                  y={P.t}
                  width={16}
                  height={H - P.t - P.b}
                  fill="transparent"
                  onPointerEnter={() => setTip({ x: (x(o) / W) * 100, y: (y(r) / H) * 100, text: `${i.team} · over ${o}: ${r} runs${w ? `, ${w} wkt` : ''}` })}
                  onPointerLeave={() => setTip(null)}
                />
              ))}
            </g>
          )
        })}
      </svg>
      {tip ? (
        <div className="tip" style={{ left: `${tip.x}%`, top: `${tip.y}%` }}>
          {tip.text}
        </div>
      ) : null}
      <div className="legend mono muted" style={{ marginTop: 8 }}>
        {series.map((i) => (
          <span key={i.no}>
            <i style={{ background: teamColor(i.team) }} />
            {i.team} · {i.runs}/{i.wkts}
          </span>
        ))}
        <span>○ wickets</span>
      </div>
    </div>
  )
}

export function Manhattan({ inn, color }: { inn: Innings; color: string }) {
  const [tip, setTip] = useState<Tip>(null)
  const W = 640
  const H = 220
  const P = { l: 30, r: 8, t: 14, b: 24 }
  const max = Math.max(12, ...inn.overs.map((o) => o.runs)) * 1.1
  const bw = (W - P.l - P.r) / 20
  const y = (r: number) => H - P.b - (r / max) * (H - P.t - P.b)
  const show = (o: Innings['overs'][number]) => {
    const cx = P.l + o.over * bw + bw / 2
    setTip({ x: (cx / W) * 100, y: (y(o.runs) / H) * 100, text: `Over ${o.over + 1} · ${o.bowler} · ${o.runs} runs${o.wkts ? ` · ${o.wkts} wkt` : ''}` })
  }
  return (
    <div style={{ position: 'relative' }}>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="group" aria-label={`Runs per over, ${inn.team} innings`}>
        {[0, 0.5, 1].map((f) => (
          <g key={f}>
            <line className="grid" x1={P.l} x2={W - P.r} y1={y(max * f)} y2={y(max * f)} />
            <text x={P.l - 6} y={y(max * f) + 3} textAnchor="end">
              {Math.round(max * f)}
            </text>
          </g>
        ))}
        {inn.overs.map((o) => (
          <g key={o.over}>
            <rect
              className="bar"
              tabIndex={0}
              role="img"
              aria-label={`Over ${o.over + 1}: ${o.runs} runs${o.wkts ? `, ${o.wkts} wicket` : ''}, bowled by ${o.bowler}`}
              x={P.l + o.over * bw + 3}
              y={y(o.runs)}
              width={bw - 6}
              height={Math.max(1, H - P.b - y(o.runs))}
              rx="3"
              fill={color}
              opacity={tip && !tip.text.startsWith(`Over ${o.over + 1} `) ? 0.45 : 1}
              onPointerEnter={() => show(o)}
              onPointerLeave={() => setTip(null)}
              onFocus={() => show(o)}
              onBlur={() => setTip(null)}
            />
            {Array.from({ length: o.wkts }, (_, i) => (
              <circle key={i} cx={P.l + o.over * bw + bw / 2} cy={y(o.runs) - 7 - i * 9} r="3.5" fill="var(--red-2)" />
            ))}
            {(o.over + 1) % 5 === 0 || o.over === 0 ? (
              <text x={P.l + o.over * bw + bw / 2} y={H - 8} textAnchor="middle">
                {o.over + 1}
              </text>
            ) : null}
          </g>
        ))}
      </svg>
      {tip ? (
        <div className="tip" style={{ left: `${tip.x}%`, top: `${tip.y}%` }}>
          {tip.text}
        </div>
      ) : null}
    </div>
  )
}

export function ScoringMix({ inn }: { inn: Innings }) {
  const m = inn.mix
  const parts = [
    { k: 'Dots', v: m.dots, c: 'var(--fg-3)' },
    { k: '1s', v: m.ones, c: 'color-mix(in srgb, var(--mon) 45%, var(--panel))' },
    { k: '2s', v: m.twos, c: 'color-mix(in srgb, var(--mon) 75%, var(--panel))' },
    { k: '3s', v: m.threes, c: 'var(--mon)' },
    { k: '4s', v: m.fours, c: 'var(--blue)' },
    { k: '6s', v: m.sixes, c: 'var(--gold)' },
    { k: 'Extras', v: m.extras, c: 'var(--red-2)' },
  ]
  const total = parts.reduce((a, p) => a + p.v, 0) || 1
  return (
    <div>
      <div style={{ display: 'flex', height: 14, borderRadius: 99, overflow: 'hidden', gap: 2 }} role="img" aria-label={parts.map((p) => `${p.k} ${p.v}`).join(', ')}>
        {parts.map((p) => (p.v ? <span key={p.k} style={{ flex: p.v, background: p.c }} title={`${p.k}: ${p.v}`} /> : null))}
      </div>
      <div className="legend mono muted" style={{ marginTop: 10 }}>
        {parts.map((p) => (
          <span key={p.k}>
            <i style={{ background: p.c, height: 10, width: 10, borderRadius: 3 }} />
            {p.k} {p.v} ({Math.round((p.v / total) * 100)}%)
          </span>
        ))}
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ scorecard
export function Scorecard({ inn, bowlingTeam }: { inn: Innings; bowlingTeam: string }) {
  return (
    <div className="stack">
      <div className="table-wrap">
        <table className="card-table">
          <caption className="sr-only">{inn.team} batting</caption>
          <thead>
            <tr>
              <th scope="col">Batter</th>
              <th scope="col">R</th>
              <th scope="col">B</th>
              <th scope="col">4s</th>
              <th scope="col">6s</th>
              <th scope="col">SR</th>
            </tr>
          </thead>
          <tbody>
            {inn.bat.map((p) => (
              <tr key={p.id}>
                <td>
                  <b>{p.name}</b>
                  <div className="how" style={{ color: 'var(--fg-2)', fontSize: 12 }}>
                    {p.out ?? 'not out'}
                  </div>
                </td>
                <td>
                  <b>{p.runs}</b>
                </td>
                <td>{p.balls}</td>
                <td>{p.fours}</td>
                <td>{p.sixes}</td>
                <td>{p.balls ? ((p.runs * 100) / p.balls).toFixed(1) : '—'}</td>
              </tr>
            ))}
            <tr>
              <td className="how">
                Extras (wd {inn.extras.wide}, nb {inn.extras.noball}, b {inn.extras.bye}, lb {inn.extras.legbye})
              </td>
              <td>{inn.extras.total}</td>
              <td colSpan={4} />
            </tr>
            <tr>
              <td>
                <b>Total</b>
              </td>
              <td>
                <b>
                  {inn.runs}/{inn.wkts}
                </b>
              </td>
              <td colSpan={4} className="how">
                {oversStr(inn.legal)} overs · RR {rate(inn.runs, inn.legal).toFixed(2)}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      {inn.fow.length ? (
        <p className="muted" style={{ margin: 0, fontSize: 13 }}>
          <span className="mono">Fall of wickets · </span>
          {inn.fow.map((f) => `${f.wkts}-${f.runs} (${f.name}, ${f.overs})`).join(' · ')}
        </p>
      ) : null}
      <div className="table-wrap">
        <table className="card-table">
          <caption className="sr-only">{bowlingTeam} bowling</caption>
          <thead>
            <tr>
              <th scope="col">Bowler</th>
              <th scope="col">O</th>
              <th scope="col">R</th>
              <th scope="col">W</th>
              <th scope="col">Econ</th>
              <th scope="col">Dots</th>
              <th scope="col">Wd/Nb</th>
            </tr>
          </thead>
          <tbody>
            {inn.bowl.map((p) => (
              <tr key={p.id}>
                <td>
                  <b>{p.name}</b>
                </td>
                <td>{oversStr(p.legal)}</td>
                <td>{p.runs}</td>
                <td>
                  <b>{p.wkts}</b>
                </td>
                <td>{rate(p.runs, p.legal).toFixed(2)}</td>
                <td>{p.dots}</td>
                <td>
                  {p.wides}/{p.noballs}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ summaries (G2)
type Summary = { type: 'summary'; game: number; innings: number; headline: string; highlights: string[]; source: 'ai' | 'template'; createdAt: string }

export function Summaries() {
  const [items, setItems] = useState<Summary[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [all, setAll] = useState(false)
  useEffect(() => {
    api<{ summaries: Summary[] }>(`/api/matches/${MATCH_ID}/summaries`)
      .then((r) => setItems(r.summaries))
      .catch((e: Error) => setError(e.message))
  }, [])
  useLiveEvent('summary', (e) => setItems((s) => [e as unknown as Summary, ...(s ?? [])].slice(0, 10)))
  if (error) return <StateView kind="error" title="Summaries unavailable">{error}</StateView>
  if (!items) return <div className="skeleton" style={{ height: 120 }} />
  if (!items.length) return <StateView kind="empty" title="No innings completed yet">A summary with three highlights appears the moment an innings ends.</StateView>
  return (
    <div className="stack">
      {items.slice(0, all ? 10 : 2).map((s, i) => (
        <details key={`${s.game}-${s.innings}`} className="pad summary" open={i === 0}>
          <summary>
          <div className="mono muted" style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
            <span>
              Game {s.game} · Innings {s.innings}
            </span>
            <span className={`badge${s.source === 'ai' ? ' ai' : ''}`}>{s.source === 'ai' ? 'AI · verified' : 'Template'}</span>
          </div>
          <h4>{s.headline}</h4>
          </summary>
          <ol style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 6 }}>
            {s.highlights.map((h, i) => (
              <li key={i}>{h}</li>
            ))}
          </ol>
        </details>
      ))}
      {items.length > 2 ? (
        <button className="pill sm plain" onClick={() => setAll((v) => !v)} aria-expanded={all}>
          {all ? 'Show fewer' : `View all ${items.length}`}
        </button>
      ) : null}
    </div>
  )
}

// ------------------------------------------------------------------ celebrations
const FX = {
  SIX: { bg: 'linear-gradient(100deg,#b9781c,#e9b54c 60%,#f6d58a)', word: 'SIX', particles: ['#f3d27a', '#ffffff', '#e9b54c', '#f28c1b', '#2dd4bf'] },
  FOUR: { bg: 'linear-gradient(100deg,#1a33c9,#3d5cff 60%,#7d93ff)', word: 'FOUR', particles: ['#ffffff', '#9fb2ff', '#3d5cff'] },
  WICKET: { bg: 'linear-gradient(100deg,#7d0c16,#c41c33 60%,#ef4b62)', word: 'WICKET', particles: ['#ffffff', '#ff8a8a', '#e0334f', '#f1e4d2'] },
} as const

// One controller, used only by the main Live Arena scoreboard. A celebration plays only for a
// ball that is new to this tab (seq beyond the last one handled, kept across refreshes), only
// while the feed is live (live.tsx drops history, replays and reconnect catch-up) and the tab is
// visible, and at most once per COOLDOWN. Inside the cooldown the moment shows as a compact
// scoreboard chip; a wicket chip is never replaced by a boundary chip.
const COOLDOWN = 15_000
const DURATION: Record<Exclude<FxLevel, 'off'>, number> = { full: 1800, minimal: 1100 }
const SEQ_KEY = 'kb.fx.seq'
let handled = Number(sessionStorage.getItem(SEQ_KEY) ?? 0) || 0
let lastMajor = 0

function useCelebration(level: FxLevel) {
  const { fx } = useLive()
  const [show, setShow] = useState<{ ball: Ball; level: 'full' | 'minimal' } | null>(null)
  const [pulse, setPulse] = useState<Ball | null>(null)
  const pulseRef = useRef<Ball | null>(null)
  const timers = useRef<{ show?: number; pulse?: number }>({})
  useEffect(() => {
    const t = timers.current
    return () => {
      window.clearTimeout(t.show)
      window.clearTimeout(t.pulse)
    }
  }, [])
  useEffect(() => {
    if (!fx?.event || level === 'off' || fx.seq <= handled) return
    handled = fx.seq
    sessionStorage.setItem(SEQ_KEY, String(fx.seq))
    if (document.hidden) return
    const now = Date.now()
    const t = timers.current
    if (now - lastMajor >= COOLDOWN) {
      lastMajor = now
      setShow({ ball: fx, level })
      window.clearTimeout(t.show)
      t.show = window.setTimeout(() => setShow(null), DURATION[level])
      return
    }
    if (pulseRef.current?.event === 'WICKET' && fx.event !== 'WICKET') return
    pulseRef.current = fx
    setPulse(fx)
    window.clearTimeout(t.pulse)
    t.pulse = window.setTimeout(() => {
      pulseRef.current = null
      setPulse(null)
    }, 3500)
  }, [fx, level])
  return { show, pulse }
}

// Ball flight drawn on one canvas: a seam-lit ball with a fading motion trail. FOUR skims low
// along the turf to the rope, SIX climbs on a parabola into the lights; WICKET has no ball.
function useBallFlight(ev: string, on: boolean) {
  const canvas = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const c = canvas.current
    if (!on || !c || ev === 'WICKET') return
    const ctx = c.getContext('2d')
    if (!ctx) return
    const w = innerWidth
    const h = innerHeight
    const dpr = Math.min(devicePixelRatio, w < 700 ? 1.5 : 2)
    c.width = w * dpr
    c.height = h * dpr
    ctx.scale(dpr, dpr)
    const six = ev === 'SIX'
    const r = Math.max(9, Math.min(w, h) * 0.022)
    const path = (t: number) =>
      six ? { x: w * (0.12 + 0.8 * t), y: h * (0.86 - 1.25 * t + 0.95 * t * t), s: 1 + 0.6 * Math.sin(Math.PI * t) } : { x: w * (0.05 + 0.95 * t), y: h * (0.8 - 0.1 * t) + Math.sin(t * 9) * h * 0.012 * (1 - t), s: 1 }
    const glow = six ? '255,210,120' : '150,175,255'
    let raf = 0
    const t0 = performance.now()
    const tick = (now: number) => {
      const t = Math.min(1, (now - t0) / 1100)
      ctx.clearRect(0, 0, w, h)
      for (let i = 14; i >= 0; i--) {
        const k = Math.max(0, t - i * 0.018)
        const q = path(k)
        ctx.fillStyle = `rgba(${glow},${(0.32 * (1 - i / 15)).toFixed(3)})`
        ctx.beginPath()
        ctx.arc(q.x, q.y, r * q.s * (1 - i / 22), 0, Math.PI * 2)
        ctx.fill()
      }
      const q = path(t)
      const g = ctx.createRadialGradient(q.x - r * 0.35 * q.s, q.y - r * 0.35 * q.s, r * 0.1, q.x, q.y, r * q.s)
      g.addColorStop(0, '#ff8a7a')
      g.addColorStop(0.55, '#c0182c')
      g.addColorStop(1, '#5a0710')
      ctx.fillStyle = g
      ctx.beginPath()
      ctx.arc(q.x, q.y, r * q.s, 0, Math.PI * 2)
      ctx.fill()
      ctx.strokeStyle = 'rgba(255,240,220,0.85)'
      ctx.lineWidth = Math.max(1, r * 0.12)
      ctx.beginPath()
      ctx.arc(q.x, q.y, r * q.s * 0.7, -0.9 + t * 14, 0.9 + t * 14)
      ctx.stroke()
      if (t < 1) raf = requestAnimationFrame(tick)
      else ctx.clearRect(0, 0, w, h)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [ev, on])
  return canvas
}

function Stumps() {
  return (
    <svg className="cel-stumps" viewBox="0 0 120 150" aria-hidden="true">
      <defs>
        <linearGradient id="stump" x1="0" x2="1">
          <stop offset="0" stopColor="#c9a46c" />
          <stop offset="0.45" stopColor="#f6e2bd" />
          <stop offset="1" stopColor="#9c7a46" />
        </linearGradient>
      </defs>
      <rect className="st s1" x="22" y="30" width="10" height="118" rx="4" fill="url(#stump)" />
      <rect className="st s2" x="55" y="30" width="10" height="118" rx="4" fill="url(#stump)" />
      <rect className="st s3" x="88" y="30" width="10" height="118" rx="4" fill="url(#stump)" />
      <rect className="bail b1" x="24" y="22" width="36" height="7" rx="3.5" fill="#f1d9ae" />
      <rect className="bail b2" x="60" y="22" width="36" height="7" rx="3.5" fill="#f1d9ae" />
    </svg>
  )
}

function Celebration({ ball: show, level }: { ball: Ball; level: 'full' | 'minimal' }) {
  const reduced = useReducedMotion()
  const ev = show.event ?? 'FOUR'
  const canvas = useBallFlight(ev, !!show.event && level === 'full' && !reduced)
  if (!show.event) return null
  const f = FX[show.event]
  const sub = show.wicket ? `${show.wicket.playerOut.name} · ${show.wicket.kind}` : `${show.batter.name} · off ${show.bowler.name}`
  if (level === 'minimal')
    return (
      <div className={`celebrate minimal${reduced ? ' reduced' : ''}`} role="status" aria-live="polite">
        <div className="cel-band" style={{ ['--cel' as string]: f.bg }} key={show.seq}>
          <b>{f.word}</b>
          <span>{sub}</span>
        </div>
      </div>
    )
  // Full: a broadcast takeover over the whole viewport, portalled to <body>. It never takes
  // input (pointer-events: none), animates only transform and opacity, and leaves the page,
  // the live score underneath and every control usable while it plays.
  return createPortal(
    <div className={`cel-full${reduced ? ' reduced' : ''}`} data-k={show.event} role="status" aria-live="polite" key={show.seq}>
      <div className="cel-tint" aria-hidden="true" />
      {show.event === 'SIX' ? <div className="cel-beams" aria-hidden="true" /> : null}
      <canvas ref={canvas} aria-hidden="true" />
      {show.event === 'WICKET' ? <Stumps /> : null}
      <div className="cel-word">
        <b data-t={f.word}>{f.word}</b>
        <span>{sub}</span>
      </div>
    </div>,
    document.body,
  )
}
