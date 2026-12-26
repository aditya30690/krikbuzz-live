import { useState } from 'react'
import { Commentary, Manhattan, ScoringMix, Scorecard, Scoreboard, Summaries, WormChart, useCurrentGame } from '../components/arena'
import { Insights } from '../components/insights'
import { AskPanel, ChatPanel, Leaderboard, PredictPanel } from '../components/social'
import { Icon, teamColor } from '../components/brand'
import { BottomTabs, LiveChip, StateView } from '../components/ui'
import { oversStr } from '../lib/cricket'
import { useLive } from '../lib/live'
import { Link } from '../lib/router'

function Box({ title, aside, accent, children }: { title: string; aside?: React.ReactNode; accent?: string; children: React.ReactNode }) {
  return (
    <section className="surface pad" style={accent ? { ['--accent' as string]: accent } : undefined}>
      <div className="section-title">
        <h2>{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  )
}

type Game = NonNullable<ReturnType<typeof useCurrentGame>>

/** Plain-text scorecard of the current game, built only from the recorded deliveries. */
function scorecardText(g: Game, name: (s: string) => string, other: (s: string) => string): string {
  const pad = (v: string | number, n: number) => String(v).padStart(n)
  const out = [`Krikbuzz Live · game ${g.last.game} scorecard`, `Saved ${new Date().toLocaleString()} (not live)`, '']
  for (const i of [g.first, g.second]) {
    if (!i) continue
    out.push(`Innings ${i.no} · ${name(i.team)} ${i.runs}/${i.wkts} (${oversStr(i.legal)} ov)${i.complete ? '' : ' · in progress'}`)
    out.push(`  ${'Batter'.padEnd(24)}${pad('R', 5)}${pad('B', 5)}${pad('4s', 5)}${pad('6s', 5)}  How out`)
    for (const b of i.bat) out.push(`  ${b.name.padEnd(24)}${pad(b.runs, 5)}${pad(b.balls, 5)}${pad(b.fours, 5)}${pad(b.sixes, 5)}  ${b.out ?? 'not out'}`)
    const x = i.extras
    out.push(`  Extras ${x.total} (wd ${x.wide}, nb ${x.noball}, b ${x.bye}, lb ${x.legbye})`)
    if (i.fow.length) out.push(`  Fall of wickets: ${i.fow.map((f) => `${f.wkts}-${f.runs} (${f.name}, ${f.overs})`).join(', ')}`)
    out.push(`  ${`Bowler (${name(other(i.team))})`.padEnd(24)}${pad('O', 6)}${pad('R', 5)}${pad('W', 5)}${pad('Dots', 6)}`)
    for (const b of i.bowl) out.push(`  ${b.name.padEnd(24)}${pad(oversStr(b.legal), 6)}${pad(b.runs, 5)}${pad(b.wkts, 5)}${pad(b.dots, 6)}`)
    out.push('')
  }
  out.push(`${location.origin}/arena`)
  return out.join('\n')
}

function MatchExport({ g }: { g: Game }) {
  const { teamName, otherTeam } = useLive()
  const [note, setNote] = useState('')
  const download = () => {
    const url = URL.createObjectURL(new Blob([scorecardText(g, teamName, otherTeam)], { type: 'text/plain;charset=utf-8' }))
    const a = Object.assign(document.createElement('a'), { href: url, download: `krikbuzz-game-${g.last.game}-scorecard.txt` })
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  const share = async () => {
    const i = g.cur
    const text = `${teamName(i.team)} ${i.runs}/${i.wkts} (${oversStr(i.legal)} ov), live on Krikbuzz Live`
    const url = `${location.origin}/arena`
    try {
      if (navigator.share) await navigator.share({ title: 'Krikbuzz Live', text, url })
      else {
        await navigator.clipboard.writeText(`${text} ${url}`)
        setNote('Link copied')
      }
    } catch (e) {
      if ((e as Error).name !== 'AbortError') setNote('Could not share from this browser')
    }
  }
  return (
    <div className="hero-meta" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
      <button type="button" className="pill sm" onClick={download}>
        <Icon name="download" size={14} /> Download scorecard
      </button>
      <button type="button" className="pill sm" onClick={share}>
        <Icon name="share" size={14} /> Share match
      </button>
      <span className="muted small" role="status" aria-live="polite">
        {note}
      </span>
    </div>
  )
}

function Stats() {
  const g = useCurrentGame()
  const { otherTeam, loading } = useLive()
  const [pick, setPick] = useState<1 | 2 | null>(null)
  if (loading) return <div className="skeleton" style={{ height: 400, marginTop: 14 }} />
  if (!g) return <StateView kind="empty" title="No deliveries yet" />
  const inn = (pick === 2 ? g.second : pick === 1 ? g.first : g.cur) ?? g.cur
  const p = inn.partnership
  const balls = inn.legal || 1
  return (
    <div className="stack" style={{ marginTop: 14 }}>
      <div className="tabs" role="tablist" aria-label="Innings">
        {[g.first, g.second].map((i) =>
          i ? (
            <button key={i.no} role="tab" aria-selected={inn.no === i.no} onClick={() => setPick(i.no as 1 | 2)}>
              Innings {i.no} · {i.team} {i.runs}/{i.wkts}
            </button>
          ) : null,
        )}
      </div>
      <div className="stat-grid five">
        <div className="stat" style={{ ['--tint' as string]: 'var(--blue)' }}>
          <span>Boundaries</span>
          <b>
            {inn.mix.fours}×4 · {inn.mix.sixes}×6
          </b>
        </div>
        <div className="stat" style={{ ['--tint' as string]: 'var(--fg-3)' }}>
          <span>Dot balls</span>
          <b>{Math.round((inn.mix.dots / balls) * 100)}%</b>
        </div>
        <div className="stat" style={{ ['--tint' as string]: 'var(--red)' }}>
          <span>Extras</span>
          <b>{inn.extras.total}</b>
        </div>
        <div className="stat" style={{ ['--tint' as string]: 'var(--mon)' }}>
          <span>{inn.complete ? 'Last stand' : 'Partnership'}</span>
          <b>
            {p.runs} <small className="muted">({p.balls})</small>
          </b>
        </div>
        <div className="stat" style={{ ['--tint' as string]: 'var(--thr)' }}>
          <span>Overs</span>
          <b>{oversStr(inn.legal)}</b>
        </div>
      </div>
      <div className="cols">
        <div className="stack">
          <Box title="Worm" aside={<span className="mono muted">Cumulative runs</span>}>
            <WormChart inns={[g.first, g.second]} />
          </Box>
          <Box title="Manhattan" aside={<span className="mono muted">Runs per over · ● wicket</span>}>
            <Manhattan inn={inn} color={teamColor(inn.team)} />
          </Box>
          <Box title="Scoring mix">
            <ScoringMix inn={inn} />
          </Box>
        </div>
        <div className="stack">
          <Box title="Scorecard" aside={<span className="mono muted">{inn.team} batting</span>}>
            <Scorecard inn={inn} bowlingTeam={otherTeam(inn.team)} />
            <MatchExport g={g} />
          </Box>
          <Box title="Innings summaries" aside={<span className="mono muted">3 highlights each</span>}>
            <Summaries />
          </Box>
        </div>
      </div>
    </div>
  )
}

const HEADS: Record<string, [string, string]> = {
  '/arena': ['Live Arena', 'Every ball, the moment it happens'],
  '/arena/stats': ['Match Analytics', 'Scorecards and charts from stored ball data'],
  '/arena/predict': ['Prediction Arena', 'Call the next over · 10 exact, 3 adjacent'],
  '/arena/fans': ['Fan Zone', 'Live chat · AI moderated'],
  '/arena/ask': ['Ask the Match', 'Answers grounded in this match only'],
}

function Features() {
  const items = [
    { to: '/arena/predict', cls: 'predict', icon: 'predict', title: 'Predict', sub: 'Next over runs' },
    { to: '/arena/ask', cls: 'ask', icon: 'ask', title: 'Ask AI', sub: 'Grounded answers' },
    { to: '/arena/fans', cls: 'fans', icon: 'fans', title: 'Fan Zone', sub: 'Live chat' },
    { to: '/arena/stats', cls: 'stats', icon: 'stats', title: 'Analytics', sub: 'Worm · Manhattan' },
  ] as const
  return (
    <nav className="cta-grid" aria-label="Match features">
      {items.map((c) => (
        <Link key={c.to} to={c.to} className={`cta ${c.cls}`}>
          <Icon name={c.icon} size={22} />
          <span>
            <b>{c.title}</b>
            <br />
            <small>{c.sub} →</small>
          </span>
          <Icon name={c.icon} className="deco" />
        </Link>
      ))}
    </nav>
  )
}

export default function Arena({ tab }: { tab: string }) {
  const [title, sub] = HEADS[tab] ?? HEADS['/arena']
  return (
    <>
      <main className="wrap" id="main">
        <div className="page-head">
          <div>
            <span className="kicker">{sub}</span>
            <h1>{title}</h1>
          </div>
          {tab !== '/arena' && tab !== '/arena/stats' ? <LiveChip /> : null}
        </div>
        {tab === '/arena' ? (
          <div className="stack">
            <Scoreboard />
            <Features />
            <Insights />
            <div className="cols">
              <Box title="Commentary" accent="var(--red)" aside={<span className="mono muted">AI labelled</span>}>
                <div className="feed-scroll">
                  <Commentary />
                </div>
              </Box>
              <div className="stack">
                <Box title="Leaderboard" accent="var(--thr)" aside={<Link to="/arena/predict" className="pill sm">Predict →</Link>}>
                  <Leaderboard limit={8} />
                </Box>
                <Box title="Innings summaries" accent="var(--mon)">
                  <Summaries />
                </Box>
              </div>
            </div>
          </div>
        ) : tab === '/arena/stats' ? (
          <>
            <Scoreboard compact />
            <Stats />
          </>
        ) : tab === '/arena/predict' ? (
          <div className="stack">
            <div className="cols">
              <Box title="Next over" accent="var(--thr)">
                <PredictPanel />
              </Box>
              <Box title="Leaderboard" accent="var(--gold)">
                <Leaderboard limit={25} />
              </Box>
            </div>
            <Insights />
          </div>
        ) : tab === '/arena/fans' ? (
          <div className="cols">
            <section className="surface pad">
              <ChatPanel />
            </section>
            <Box title="Latest balls" accent="var(--red)">
              <Commentary limit={8} />
            </Box>
          </div>
        ) : (
          <div className="cols">
            <section className="surface pad">
              <AskPanel />
            </section>
            <Box title="Latest balls" accent="var(--red)">
              <Commentary limit={8} />
            </Box>
          </div>
        )}
      </main>
      <BottomTabs />
    </>
  )
}
