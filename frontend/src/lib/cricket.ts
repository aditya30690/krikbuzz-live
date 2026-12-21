// Scorecards and analytics derived from the stored ball-by-ball data (same rules as the
// backend's facts builder: wides/no-balls are charged to the bowler, byes/leg-byes are not,
// a wide is not a ball faced, run outs are not bowler wickets).

export type Player = { id: number; name: string }
export type Ball = {
  type: 'ball'
  seq: number
  matchId: string
  game: number
  innings: number
  over: number
  ball: number
  label: string
  legal: boolean
  battingTeam: string
  batter: Player
  nonStriker: Player
  bowler: Player
  runs: number
  runsBat: number
  extras: { type: 'wide' | 'noball' | 'bye' | 'legbye'; runs: number } | null
  boundary: boolean
  wicket: { kind: string; playerOut: Player } | null
  freeHit: boolean
  event: 'FOUR' | 'SIX' | 'WICKET' | null
  marker: 'over_end' | 'innings_end' | 'match_end' | null
  score: { runs: number; wickets: number; overs: string; legalBalls: number; runRate: number }
  commentary?: { text: string; source: 'ai' | 'template' }
  result?: string
  ts?: number
}

export const oversStr = (legal: number) => `${Math.floor(legal / 6)}.${legal % 6}`
export const rate = (runs: number, legal: number) => (legal ? Math.round((runs * 600) / legal) / 100 : 0)

export type BatRow = Player & { runs: number; balls: number; fours: number; sixes: number; out: string | null; order: number }
export type BowlRow = Player & { legal: number; runs: number; wkts: number; wides: number; noballs: number; dots: number }
export type OverRow = { over: number; runs: number; wkts: number; bowler: string; balls: Ball[] }

export type Innings = {
  no: number
  team: string
  runs: number
  wkts: number
  legal: number
  bat: BatRow[]
  bowl: BowlRow[]
  extras: { wide: number; noball: number; bye: number; legbye: number; total: number }
  overs: OverRow[]
  fow: { wkts: number; runs: number; overs: string; name: string }[]
  partnership: { runs: number; balls: number }
  mix: { dots: number; ones: number; twos: number; threes: number; fours: number; sixes: number; extras: number }
  complete: boolean
  last: Ball | null
}

export function innings(balls: Ball[], no: number): Innings | null {
  const list = balls.filter((b) => b.innings === no)
  if (!list.length) return null
  const bat = new Map<number, BatRow>()
  const bowl = new Map<number, BowlRow>()
  const overs = new Map<number, OverRow>()
  const inn: Innings = {
    no,
    team: list[0].battingTeam,
    runs: 0,
    wkts: 0,
    legal: 0,
    bat: [],
    bowl: [],
    extras: { wide: 0, noball: 0, bye: 0, legbye: 0, total: 0 },
    overs: [],
    fow: [],
    partnership: { runs: 0, balls: 0 },
    mix: { dots: 0, ones: 0, twos: 0, threes: 0, fours: 0, sixes: 0, extras: 0 },
    complete: false,
    last: list[list.length - 1],
  }
  const batter = (p: Player) => {
    let r = bat.get(p.id)
    if (!r) bat.set(p.id, (r = { ...p, runs: 0, balls: 0, fours: 0, sixes: 0, out: null, order: bat.size }))
    return r
  }
  for (const b of list) {
    const s = batter(b.batter)
    batter(b.nonStriker)
    let w = bowl.get(b.bowler.id)
    if (!w) bowl.set(b.bowler.id, (w = { ...b.bowler, legal: 0, runs: 0, wkts: 0, wides: 0, noballs: 0, dots: 0 }))
    const ex = b.extras
    if (ex?.type !== 'wide') s.balls++
    s.runs += b.runsBat
    if (b.boundary && b.runsBat === 4) (s.fours++, inn.mix.fours++)
    else if (b.boundary && b.runsBat === 6) (s.sixes++, inn.mix.sixes++)
    else if (!ex) {
      const k = (['dots', 'ones', 'twos', 'threes'] as const)[b.runsBat]
      if (k) inn.mix[k]++
    }
    if (ex) {
      inn.extras[ex.type] += ex.runs
      inn.extras.total += ex.runs
      inn.mix.extras++
    }
    if (b.legal) w.legal++
    if (ex?.type === 'wide' || ex?.type === 'noball') {
      w.runs += b.runs
      if (ex.type === 'wide') w.wides++
      else w.noballs++
    } else w.runs += b.runsBat
    if (b.legal && b.runs === 0) w.dots++
    let o = overs.get(b.over)
    if (!o) overs.set(b.over, (o = { over: b.over, runs: 0, wkts: 0, bowler: b.bowler.name, balls: [] }))
    o.runs += b.runs
    o.balls.push(b)
    inn.partnership.runs += b.runs
    if (b.legal) inn.partnership.balls++
    if (b.wicket) {
      batter(b.wicket.playerOut).out = b.wicket.kind
      if (b.wicket.kind !== 'run out') w.wkts++
      o.wkts++
      inn.fow.push({ wkts: b.score.wickets, runs: b.score.runs, overs: b.score.overs, name: b.wicket.playerOut.name })
      inn.partnership = { runs: 0, balls: 0 }
    }
    inn.runs = b.score.runs
    inn.wkts = b.score.wickets
    inn.legal = b.score.legalBalls
    if (b.marker === 'innings_end' || b.marker === 'match_end') inn.complete = true
  }
  inn.bat = [...bat.values()].sort((a, b) => a.order - b.order)
  inn.bowl = [...bowl.values()]
  inn.overs = [...overs.values()].sort((a, b) => a.over - b.over)
  return inn
}

export function game(balls: Ball[], gameNo: number) {
  const g = balls.filter((b) => b.game === gameNo)
  const first = innings(g, 1)
  const second = innings(g, 2)
  return { first, second, balls: g, target: first?.complete ? first.runs + 1 : null }
}

/** The over fans can still predict, or null if none is open right now. */
export function nextOpenOver(last: Ball | null): { innings: number; over: number; nextGame: boolean } | null {
  if (!last) return { innings: 1, over: 0, nextGame: false }
  if (last.marker === 'match_end') return { innings: 1, over: 0, nextGame: true }
  if (last.marker === 'innings_end') return last.innings === 1 ? { innings: 2, over: 0, nextGame: false } : null
  return last.over + 1 <= 19 ? { innings: last.innings, over: last.over + 1, nextGame: false } : null
}

export const BUCKETS = ['0-5', '6-10', '11+'] as const
export type Bucket = (typeof BUCKETS)[number]

export function ballChip(b: Ball): { text: string; kind: string } {
  if (b.wicket) return { text: 'W', kind: 'w' }
  if (b.extras?.type === 'wide') return { text: `${b.runs > 1 ? b.runs : ''}wd`, kind: 'x' }
  if (b.extras?.type === 'noball') return { text: `${b.runs > 1 ? b.runs : ''}nb`, kind: 'x' }
  if (b.extras) return { text: `${b.runs}${b.extras.type === 'bye' ? 'b' : 'lb'}`, kind: 'x' }
  if (b.event === 'SIX') return { text: '6', kind: 's' }
  if (b.event === 'FOUR') return { text: '4', kind: 'f' }
  return { text: b.runs ? String(b.runs) : '•', kind: b.runs ? 'r' : 'd' }
}
