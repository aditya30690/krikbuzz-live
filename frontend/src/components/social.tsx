import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { api, ApiError } from '../lib/api'
import { useAuth } from '../lib/auth'
import { BUCKETS, nextOpenOver, type Bucket } from '../lib/cricket'
import { MATCH_ID, useLive, useLiveEvent } from '../lib/live'
import { Link } from '../lib/router'
import { useOnline } from '../lib/pwa'
import { speak, speechOutSupported, stopSpeaking, useVoice, voiceSupported } from '../lib/speech'
import { Avatar, Icon } from './brand'
import { StateView } from './ui'

export type Prediction = { id: number; game: number; innings: number; over: number; bucket: Bucket; status: 'pending' | 'settled' | 'void'; points: number | null; overRuns: number | null; createdAt: string }
type Row = { rank: number; userId: string; name: string; points: number; settled: number; exact: number }

function LoginPrompt({ what }: { what: string }) {
  return (
    <div className="state">
      <span className="mono">Log in to {what}</span>
      <div style={{ display: 'flex', gap: 8 }}>
        <Link to="/login" className="pill sm solid">
          Log in
        </Link>
        <Link to="/signup" className="pill sm">
          Sign up
        </Link>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ predictions
export function usePredictions() {
  const { user } = useAuth()
  const [mine, setMine] = useState<Prediction[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const load = useCallback(() => {
    if (!user) return setMine(null)
    api<{ predictions: Prediction[] }>(`/api/matches/${MATCH_ID}/predictions`)
      .then((r) => {
        setMine(r.predictions)
        setError(null)
      })
      .catch((e: Error) => setError(e.message))
  }, [user])
  useEffect(load, [load])
  useLiveEvent('leaderboard', load) // an over was settled: refresh my points
  return { mine, error, reload: load }
}

const BUCKET_COLORS: Record<Bucket, string> = { '0-5': 'var(--mon)', '6-10': 'var(--thr)', '11+': 'var(--red)' }
const BUCKET_HINT: Record<Bucket, string> = { '0-5': 'Tight over', '6-10': 'Par over', '11+': 'Big over' }

// Live lock countdown: an over locks when its first ball is bowled. Legal balls still to come
// before it (from the feed) x the 2.5 s delivery interval.
function LockCountdown({ over, innings, last }: { over: number; innings: number; last: { innings: number; score: { legalBalls: number } } | null }) {
  if (!last || last.innings !== innings) return <span className="mono muted small">Opens with the new innings</span>
  const left = Math.max(0, over * 6 - last.score.legalBalls)
  const pct = Math.max(0, Math.min(100, 100 - (left / 30) * 100))
  return (
    <div className="lock" aria-live="polite">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <span className="mono small">{left ? `Locks in ${left} ball${left > 1 ? 's' : ''}` : 'Locking now'}</span>
        <span className="mono small muted">≈ {Math.round(left * 2.5)} s</span>
      </div>
      <div className="lock-bar">
        <i style={{ width: `${pct}%` }} />
      </div>
    </div>
  )
}

function MyAccuracy({ items }: { items: Prediction[] }) {
  const settled = items.filter((p) => p.status === 'settled')
  const exact = settled.filter((p) => p.points === 10).length
  const near = settled.filter((p) => p.points === 3).length
  const pts = settled.reduce((n, p) => n + (p.points ?? 0), 0)
  return (
    <div className="kv-row">
      <div>
        <span>Points</span>
        <b>{pts}</b>
      </div>
      <div>
        <span>Exact · near</span>
        <b>
          {exact} · {near}
        </b>
      </div>
      <div>
        <span>Accuracy</span>
        <b>{settled.length ? `${Math.round((exact / settled.length) * 100)}%` : '—'}</b>
      </div>
    </div>
  )
}

export function PredictPanel() {
  const { user } = useAuth()
  const { balls, loading } = useLive()
  const last = balls[balls.length - 1] ?? null
  const open = nextOpenOver(last)
  const [over, setOver] = useState<number | null>(null)
  const [bucket, setBucket] = useState<Bucket | null>(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const { mine, error, reload } = usePredictions()
  const online = useOnline()

  const options = open ? Array.from({ length: Math.min(5, 20 - open.over) }, (_, i) => open.over + i) : []
  const chosen = over != null && options.includes(over) ? over : options[0]
  const already = (o: number) => !!mine?.some((p) => p.innings === open?.innings && p.over === o && p.status === 'pending' && p.game === (open?.nextGame ? (last?.game ?? 0) + 1 : last?.game))

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!open || chosen == null || !bucket) return
    setBusy(true)
    setMsg(null)
    try {
      await api(`/api/matches/${MATCH_ID}/predictions`, { body: { innings: open.innings, over: chosen, bucket } })
      setMsg({ ok: true, text: `Locked in: over ${chosen + 1} → ${bucket} runs.` })
      setBucket(null)
      reload()
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message })
    } finally {
      setBusy(false)
    }
  }

  if (!user) return <LoginPrompt what="predict overs and climb the leaderboard" />
  if (loading) return <div className="skeleton" style={{ height: 220 }} />
  return (
    <div className="stack">
      <form onSubmit={submit} className="stack" aria-describedby="predict-rules">
        <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="kicker" style={{ marginBottom: 10 }}>
            Choose an over {open?.nextGame ? '(next game)' : open ? `· innings ${open.innings}` : ''}
          </legend>
          {open ? (
            <div className="over-select" role="radiogroup" aria-label="Over">
              {options.map((o) => (
                <button type="button" key={o} role="radio" aria-checked={o === chosen} className={`pill sm${o === chosen ? ' solid' : ''}`} onClick={() => setOver(o)} disabled={already(o)}>
                  Over {o + 1}
                  {already(o) ? ' ✓' : ''}
                </button>
              ))}
            </div>
          ) : (
            <p className="muted">The innings is ending: the next window opens with the new innings.</p>
          )}
        </fieldset>
        <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="kicker" style={{ marginBottom: 10 }}>
            Runs in that over
          </legend>
          <div className="buckets" role="radiogroup" aria-label="Runs bucket">
            {BUCKETS.map((b) => (
              <button type="button" key={b} role="radio" aria-checked={bucket === b} className="bucket" style={{ ['--bk' as string]: BUCKET_COLORS[b] }} onClick={() => setBucket(b)}>
                <b>{b}</b>
                <span className="mono" style={{ opacity: 0.75 }}>
                  {BUCKET_HINT[b]}
                </span>
              </button>
            ))}
          </div>
        </fieldset>
        {open && chosen != null ? <LockCountdown over={chosen} innings={open.innings} last={open.nextGame ? null : last} /> : null}
        <button className="pill brand" disabled={!open || !bucket || busy || chosen == null || already(chosen) || !online} style={{ width: '100%' }}>
          {busy ? 'Locking in…' : 'Lock prediction'} <span className="arrow">→</span>
        </button>
        {!online ? <p className="hint" style={{ margin: 0 }}>Offline: predictions open again when you reconnect.</p> : null}
        <div id="predict-rules" className="rules">
          <span>
            <b>+10</b> exact bucket
          </span>
          <span>
            <b>+3</b> next bucket
          </span>
          <span>
            <b>0</b> otherwise
          </span>
          <span className="muted">one pick per over · locks at its first ball</span>
        </div>
        {msg ? (
          <p className={msg.ok ? 'ok-text' : 'error-text'} role={msg.ok ? 'status' : 'alert'}>
            {msg.text}
          </p>
        ) : null}
      </form>
      <div>
        <div className="section-title">
          <h3>My predictions</h3>
        </div>
        {error ? (
          <StateView kind="error" title="Couldn't load your predictions">{error}</StateView>
        ) : !mine ? (
          <div className="skeleton" style={{ height: 80 }} />
        ) : !mine.length ? (
          <StateView kind="empty" title="No predictions yet" />
        ) : (
          <div className="stack">
            <MyAccuracy items={mine} />
            <PredictionList items={mine.slice(0, 8)} />
          </div>
        )}
      </div>
    </div>
  )
}

export function PredictionList({ items }: { items: Prediction[] }) {
  return (
    <div className="table-wrap">
      <table className="card-table">
        <thead>
          <tr>
            <th scope="col">Over</th>
            <th scope="col">Pick</th>
            <th scope="col">Runs</th>
            <th scope="col">Points</th>
          </tr>
        </thead>
        <tbody>
          {items.map((p) => (
            <tr key={p.id}>
              <td>
                G{p.game} · I{p.innings} · Ov {p.over + 1}
              </td>
              <td>{p.bucket}</td>
              <td>{p.overRuns ?? '—'}</td>
              <td>{p.status === 'settled' ? <b>+{p.points}</b> : <span className="badge">{p.status}</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// ------------------------------------------------------------------ leaderboard
export function useLeaderboard() {
  const [rows, setRows] = useState<Row[] | null>(null)
  const [players, setPlayers] = useState(0)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    api<{ leaderboard: Row[]; players: number }>(`/api/matches/${MATCH_ID}/leaderboard`)
      .then((r) => {
        setRows(r.leaderboard)
        setPlayers(r.players)
      })
      .catch((e: Error) => setError(e.message))
  }, [])
  useLiveEvent('leaderboard', (e) => {
    setRows((e.leaderboard as Row[]) ?? [])
    setPlayers((e.players as number) ?? 0)
  })
  return { rows, players, error }
}

export function Leaderboard({ limit = 10 }: { limit?: number }) {
  const { user } = useAuth()
  const { rows, players, error } = useLeaderboard()
  if (error) return <StateView kind="error" title="Leaderboard unavailable">{error}</StateView>
  if (!rows) return <div className="skeleton" style={{ height: 200 }} />
  if (!rows.length) return <StateView kind="empty" title="No points yet">Points appear when the first predicted over ends.</StateView>
  const podium = limit >= 10 && rows.length >= 3 ? rows.slice(0, 3) : []
  return (
    <div className="table-wrap">
      {podium.length ? (
        <ol className="podium" aria-label="Top three">
          {[podium[1], podium[0], podium[2]].map((r) => (
            <li key={r.userId} data-r={r.rank} className={r.userId === user?.id ? 'me' : undefined}>
              <Avatar name={r.name} size={r.rank === 1 ? 46 : 38} />
              <span className="nm">{r.name}</span>
              <b>{r.points}</b>
              <i>{r.rank}</i>
            </li>
          ))}
        </ol>
      ) : null}
      <table className="card-table" aria-label={`Leaderboard, ${players} players`}>
        <thead>
          <tr>
            <th scope="col">#</th>
            <th scope="col" style={{ textAlign: 'left' }}>
              Fan
            </th>
            <th scope="col">Pts</th>
            <th scope="col">Exact</th>
          </tr>
        </thead>
        <tbody>
          {rows.slice(0, limit).map((r) => (
            <tr key={r.userId} className={r.userId === user?.id ? 'me' : undefined}>
              <td style={{ textAlign: 'left' }}>
                <span className="rank-medal" data-r={r.rank}>
                  {r.rank}
                </span>
              </td>
              <td style={{ textAlign: 'left' }}>
                <span className="row" style={{ gap: 8 }}>
                  <Avatar name={r.name} size={26} />
                  <span style={{ overflowWrap: 'anywhere' }}>{r.name}</span>
                </span>
              </td>
              <td>
                <b>{r.points}</b>
              </td>
              <td>{r.exact}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mono muted" style={{ margin: '10px 0 0' }}>
        {players} players · updates after every over
      </p>
    </div>
  )
}

// ------------------------------------------------------------------ chat
type Chat = { type: 'chat'; id: number; user: { id: string; name: string }; text: string; createdAt: string }

export function ChatPanel() {
  const { user } = useAuth()
  const [msgs, setMsgs] = useState<Chat[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [text, setText] = useState('')
  const [sendErr, setSendErr] = useState<string | null>(null)
  const [wait, setWait] = useState(0)
  const [busy, setBusy] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const stick = useRef(true)
  const [unread, setUnread] = useState(0)
  const online = useOnline()

  const seen = useRef(new Set<number>())
  const loaded = useRef(false)
  const add = useCallback((m: Chat[], initial = false) => {
    const fresh = m.filter((x) => !seen.current.has(x.id))
    fresh.forEach((x) => seen.current.add(x.id))
    if (initial) loaded.current = true
    else if (loaded.current && fresh.length && !stick.current) setUnread((n) => n + fresh.length)
    if (fresh.length || initial) setMsgs((prev) => [...(prev ?? []), ...fresh].slice(-200))
  }, [])
  const jump = () => {
    const el = box.current
    if (el) el.scrollTop = el.scrollHeight
    stick.current = true
    setUnread(0)
  }
  const reply = (name: string) => {
    setText((t) => (t.startsWith(`@${name} `) ? t : `@${name} ${t}`).slice(0, 280))
    input.current?.focus()
  }

  useEffect(() => {
    api<{ messages: Chat[] }>(`/api/matches/${MATCH_ID}/chat?limit=60`)
      .then((r) => add(r.messages, true))
      .catch((e: Error) => setError(e.message))
  }, [add])
  useLiveEvent('chat', (e) => add([e as unknown as Chat]))

  useEffect(() => {
    const el = box.current
    if (el && stick.current) el.scrollTop = el.scrollHeight
  }, [msgs])

  useEffect(() => {
    if (wait <= 0) return
    const t = window.setTimeout(() => setWait((w) => w - 1), 1000)
    return () => window.clearTimeout(t)
  }, [wait])

  const send = async (e: FormEvent) => {
    e.preventDefault()
    const t = text.trim()
    if (!t || busy || wait > 0) return
    setBusy(true)
    setSendErr(null)
    try {
      const r = await api<{ message: Chat }>(`/api/matches/${MATCH_ID}/chat`, { body: { text: t } })
      stick.current = true
      setUnread(0)
      add([r.message])
      setText('')
    } catch (err) {
      const a = err as ApiError
      if (a.status === 429) {
        setWait(Math.ceil(a.retryAfter ?? 5))
        setSendErr('Slow down: 5 messages per 10 seconds.')
      } else setSendErr(a.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="chat">
      <div className="section-title">
        <h2>Fan Zone</h2>
        <span className="mono muted">Moderated · AI + filter</span>
      </div>
      <div
        className="msgs"
        ref={box}
        role="log"
        aria-live="polite"
        aria-label="Fan chat"
        onScroll={(e) => {
          const el = e.currentTarget
          stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 60
          if (stick.current) setUnread(0)
        }}
      >
        {error ? (
          <StateView kind="error" title="Chat unavailable">{error}</StateView>
        ) : !msgs ? (
          <StateView kind="loading" title="Loading chat" />
        ) : !msgs.length ? (
          <StateView kind="empty" title="Quiet in the stands">Be the first to say something.</StateView>
        ) : (
          msgs.map((m) => (
            <div key={m.id} className={`msg-row${m.user.id === user?.id ? ' me' : ''}`}>
              <Avatar name={m.user.name} size={30} />
              <div className="msg">
                <span className="who">
                  {m.user.name} · {new Date(m.createdAt).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                </span>
                {m.text}
              </div>
              {user && m.user.id !== user.id ? (
                <button type="button" className="reply-btn" onClick={() => reply(m.user.name)} aria-label={`Reply to ${m.user.name}`} title="Reply">
                  ↩
                </button>
              ) : null}
            </div>
          ))
        )}
      </div>
      {unread ? (
        <button type="button" className="jump-latest" onClick={jump}>
          ↓ {unread} new message{unread > 1 ? 's' : ''}
        </button>
      ) : null}
      {user ? (
        <div className="emoji-bar" aria-label="Quick reactions">
          {['🏏', '🔥', '👏', '😮', '🎯', '💯'].map((e) => (
            <button key={e} type="button" onClick={() => setText((t) => (t + e).slice(0, 280))} aria-label={`Add ${e}`}>
              {e}
            </button>
          ))}
        </div>
      ) : null}
      {user ? (
        <form className="composer" onSubmit={send}>
          <label htmlFor="chat-input" className="sr-only">
            Message
          </label>
          <input id="chat-input" ref={input} className="input" value={text} maxLength={280} placeholder="Say something to the stands…" onChange={(e) => setText(e.target.value)} autoComplete="off" />
          <button className="pill brand" disabled={!text.trim() || busy || wait > 0 || !online} title={online ? undefined : 'Chat needs a connection'}>
            {wait > 0 ? `${wait}s` : online ? 'Send' : 'Offline'}
          </button>
        </form>
      ) : (
        <div className="composer" style={{ justifyContent: 'center' }}>
          <Link to="/login" className="pill sm solid">
            Log in to chat
          </Link>
        </div>
      )}
      {sendErr ? (
        <p className="error-text" role="alert" style={{ margin: '8px 0 0' }}>
          {sendErr}
        </p>
      ) : null}
    </div>
  )
}

// ------------------------------------------------------------------ ask the match
type QA = { q: string; a: string | null; error?: string; voice?: boolean }
const CATEGORIES: [string, string[]][] = [
  ['Score & chase', ["What's the score?", 'What is the required rate?']],
  ['Batting', ['Who is the top scorer?', 'How many sixes so far?']],
  ['Bowling', ['Who has the best bowling figures?', 'Which over was the most expensive?']],
]
const SUGGESTIONS = CATEGORIES.flatMap(([, q]) => q)
const ASK_KEY = 'kb.ask.v1' // this tab's conversation, kept across page changes (session only)

function CopyBtn({ text }: { text: string }) {
  const [done, setDone] = useState(false)
  return (
    <button
      type="button"
      className="copy-btn"
      onClick={() =>
        navigator.clipboard
          ?.writeText(text)
          .then(() => {
            setDone(true)
            window.setTimeout(() => setDone(false), 1500)
          })
          .catch(() => undefined)
      }
      aria-label="Copy answer"
    >
      {done ? 'Copied' : 'Copy'}
    </button>
  )
}

export function AskPanel() {
  const [items, setItems] = useState<QA[]>(() => {
    try {
      return (JSON.parse(sessionStorage.getItem(ASK_KEY) ?? '[]') as QA[]).filter((x) => x.a)
    } catch {
      return []
    }
  })
  useEffect(() => {
    sessionStorage.setItem(ASK_KEY, JSON.stringify(items.filter((x) => x.a).slice(-20)))
  }, [items])
  const [q, setQ] = useState('')
  const [busy, setBusy] = useState(false)
  const [readAloud, setReadAloud] = useState(() => localStorage.getItem('kb.speak') !== 'off')
  const box = useRef<HTMLDivElement>(null)
  const online = useOnline()
  const busyRef = useRef(false)

  const ask = async (question: string, voice = false) => {
    const text = question.trim().slice(0, 300)
    if (!text || busyRef.current) return
    if (!navigator.onLine) {
      setItems((s) => [...s, { q: text, a: null, error: 'You’re offline. Ask again when you reconnect: answers come from the live match data.' }])
      return
    }
    busyRef.current = true
    setBusy(true)
    setQ('')
    setItems((s) => [...s, { q: text, a: null, voice }])
    try {
      const r = await api<{ answer: string }>(`/api/matches/${MATCH_ID}/ask`, { body: { question: text } })
      setItems((s) => s.map((x, i) => (i === s.length - 1 ? { ...x, a: r.answer } : x)))
      if (voice && readAloud) speak(r.answer)
    } catch (err) {
      const a = err as ApiError
      setItems((s) => s.map((x, i) => (i === s.length - 1 ? { ...x, error: a.status === 429 ? `Too many questions: try again in ${a.retryAfter ?? 30}s.` : a.message } : x)))
    } finally {
      busyRef.current = false
      setBusy(false)
    }
  }
  const voice = useVoice(setQ, (t) => ask(t, true))
  const canVoice = voiceSupported()

  // Scroll only the answer list (never the page), and never return a value from the effect.
  useEffect(() => {
    const el = box.current
    if (el && items.length) el.scrollTop = el.scrollHeight
  }, [items])

  return (
    <div className="chat">
      <div className="section-title">
        <h2>Ask the Match</h2>
        {canVoice && speechOutSupported() ? (
          <button
            type="button"
            className="pill sm plain"
            role="switch"
            aria-checked={readAloud}
            onClick={() => {
              const v = !readAloud
              setReadAloud(v)
              localStorage.setItem('kb.speak', v ? 'on' : 'off')
              if (!v) stopSpeaking()
            }}
            title="Read answers to spoken questions aloud"
          >
            <Icon name="volume" size={15} /> {readAloud ? 'Voice replies on' : 'Voice replies off'}
          </button>
        ) : (
          <span className="mono muted">Grounded in ball data</span>
        )}
      </div>
      <div className="msgs" ref={box} role="log" aria-live="polite" aria-label="Questions and answers">
        {!items.length ? (
          <div className="state" style={{ margin: 'auto 0' }}>
            <span className="mono">Ask anything about this match</span>
            <p style={{ margin: 0, maxWidth: 380 }}>Answers come only from the recorded deliveries. If the data can’t support an answer, it says so instead of guessing.</p>
            <div className="ask-cats">
              {CATEGORIES.map(([cat, qs]) => (
                <div key={cat} className="ask-cat">
                  <span className="mono small muted">{cat}</span>
                  {qs.map((s) => (
                    <button key={s} className="pill sm" onClick={() => ask(s)}>
                      {s}
                    </button>
                  ))}
                </div>
              ))}
            </div>
          </div>
        ) : (
          items.map((x, i) => (
            <div key={i} style={{ display: 'grid', gap: 8 }}>
              <div className="msg me">{x.q}</div>
              <div className="msg ai">
                <span className="who">
                  Krikbuzz AI · match data only {x.a ? <CopyBtn text={x.a} /> : null}
                </span>
                {x.error ? <span className="error-text">{x.error}</span> : x.a ?? <span className="skeleton" style={{ display: 'inline-block', width: 160, height: 12 }} aria-label="Thinking" />}
              </div>
            </div>
          ))
        )}
      </div>
      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault()
          ask(q)
        }}
      >
        <label htmlFor="ask-input" className="sr-only">
          Your question
        </label>
        <input
          id="ask-input"
          className="input"
          value={q}
          maxLength={300}
          placeholder={voice.listening ? 'Listening…' : 'Ask about the match'}
          onChange={(e) => setQ(e.target.value)}
          autoComplete="off"
        />
        {canVoice ? (
          <button
            type="button"
            className={`icon-btn mic${voice.listening ? ' on' : ''}`}
            onClick={voice.listening ? voice.stop : voice.start}
            disabled={busy || !online}
            aria-pressed={voice.listening}
            aria-label={voice.listening ? 'Stop listening' : 'Ask by voice'}
            title={online ? 'Ask by voice' : 'Voice needs a connection'}
          >
            <Icon name="mic" />
          </button>
        ) : null}
        <button className="pill brand" disabled={!q.trim() || busy || !online}>
          {busy ? '…' : 'Ask'}
        </button>
      </form>
      <p className="hint" role={voice.error ? 'alert' : 'status'} style={{ margin: '8px 0 0', color: voice.error ? 'var(--red-2)' : undefined }}>
        {voice.error ??
          (!online
            ? 'Offline: questions need a connection to the live match data.'
            : voice.listening
              ? 'Listening… ask your question, it is sent when you stop speaking.'
              : canVoice
                ? 'Voice uses your browser’s speech service; nothing is recorded by Krikbuzz.'
                : 'Voice input isn’t available in this browser. Typing works everywhere.')}
      </p>
      {items.length ? (
        <div className="suggest" style={{ marginTop: 10 }}>
          <button className="pill sm plain" onClick={() => setItems([])} disabled={busy}>
            Clear
          </button>
          {SUGGESTIONS.filter((s) => !items.some((x) => x.q === s)).slice(0, 3).map((s) => (
            <button key={s} className="pill sm" onClick={() => ask(s)} disabled={busy}>
              {s}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  )
}
