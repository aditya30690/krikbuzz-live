import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Avatar, Crest, Icon, TEAMS } from '../components/brand'
import { PredictionList, type Prediction } from '../components/social'
import { StateView, StatusDot } from '../components/ui'
import { api, ApiError } from '../lib/api'
import { useAuth, type Prefs, type Session } from '../lib/auth'
import { ballChip, type Ball } from '../lib/cricket'
import { MATCH_ID, useLive } from '../lib/live'
import { FX_LEVELS, useCelebrations } from '../lib/prefs'
import { Link, navigate } from '../lib/router'
import { useInstall } from '../lib/pwa'
import { disablePush, enablePush, pushState, sendTestPush, type PushState } from '../lib/push'
import { useTheme } from '../lib/theme'
import { loginWithPasskey, passkeysSupported, registerPasskey, type Passkey } from '../lib/webauthn'

// ------------------------------------------------------------------ shared form bits
/** 0–4 score from length and character variety; the server enforces the 8-character minimum. */
function strength(pw: string) {
  if (!pw) return 0
  let s = pw.length >= 8 ? 1 : 0
  if (pw.length >= 12) s++
  const kinds = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((r) => r.test(pw)).length
  if (kinds >= 3) s++
  if (kinds === 4 && pw.length >= 10) s++
  return Math.min(4, s)
}
const STRENGTH = [
  ['Too short', 'var(--red-2)'],
  ['Weak', 'var(--red-2)'],
  ['Fair', 'var(--gold)'],
  ['Good', 'var(--mon)'],
  ['Strong', 'var(--green)'],
] as const

function PasswordField({ label, value, onChange, autoComplete, meter = false, id }: { label: string; value: string; onChange: (v: string) => void; autoComplete: string; meter?: boolean; id: string }) {
  const [show, setShow] = useState(false)
  const sc = strength(value)
  const short = meter && value.length > 0 && value.length < 8
  return (
    <div className="field">
      <label htmlFor={id}>
        <span>{label}</span>
      </label>
      <div className="pw">
        <input
          id={id}
          type={show ? 'text' : 'password'}
          required
          minLength={meter ? 8 : 1}
          maxLength={128}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          autoComplete={autoComplete}
          aria-invalid={short || undefined}
          aria-describedby={meter ? `${id}-help` : undefined}
        />
        <button type="button" onClick={() => setShow((v) => !v)} aria-label={show ? 'Hide password' : 'Show password'} aria-pressed={show}>
          <Icon name={show ? 'eyeOff' : 'eye'} />
        </button>
      </div>
      {meter ? (
        <>
          <div className="strength" aria-hidden="true">
            {[1, 2, 3, 4].map((i) => (
              <i key={i} style={{ background: value && i <= Math.max(1, sc) ? STRENGTH[sc][1] : undefined }} />
            ))}
          </div>
          <span id={`${id}-help`} className="hint" aria-live="polite">
            {value ? `${STRENGTH[sc][0]} · ` : ''}At least 8 characters; mix cases, numbers and symbols for a stronger password.
          </span>
        </>
      ) : null}
    </div>
  )
}

// Live score strip on the auth art: the real current score and this over's balls.
function AuthLive() {
  const { balls, teamName } = useLive()
  const last = balls[balls.length - 1]
  // Before the first ball arrives, hold the exact same box (hidden) so the art keeps its
  // height and the form below never jumps (measured CLS 0.22-0.45 on phones without this).
  if (!last)
    return (
      <div className="auth-live" aria-hidden="true" style={{ visibility: 'hidden' }}>
        <div className="row" style={{ gap: 10 }}>
          <span style={{ width: 34, height: 34, flex: 'none' }} />
          <div>
            <div className="mono small">·</div>
            <b className="sc">
              0/0 <small>0.0 ov</small>
            </b>
          </div>
        </div>
        <div className="chips">
          <span className="chip">·</span>
        </div>
      </div>
    )
  const over = balls.filter((b) => b.game === last.game && b.innings === last.innings && b.over === last.over)
  return (
    <div className="auth-live" aria-label="Live score">
      <div className="row" style={{ gap: 10 }}>
        <Crest team={last.battingTeam} size={34} />
        <div style={{ minWidth: 0 }}>
          <div className="mono small" style={{ opacity: 0.75 }}>
            <StatusDot /> · {teamName(last.battingTeam)}
          </div>
          <b className="sc">
            {last.score.runs}/{last.score.wickets} <small>{last.score.overs} ov</small>
          </b>
        </div>
      </div>
      <div className="chips" aria-label="This over">
        {over.map((b) => {
          const c = ballChip(b)
          return (
            <span key={b.seq} className="chip" data-k={c.kind}>
              {c.text}
            </span>
          )
        })}
      </div>
    </div>
  )
}

const PERKS = ['Predict every over and climb the live leaderboard', 'Chat with every fan watching', 'Wicket alerts, passkeys and saved preferences']

function AuthShell({ title, kicker, art, mode, children }: { title: string; kicker: string; art: ReactNode; mode?: 'login' | 'signup'; children: ReactNode }) {
  return (
    <main className="auth" id="main">
      <div className="auth-art" style={{ backgroundImage: 'url(/img/stadium.webp)' }}>
        <img className="ball-img" src="/img/ball.webp" alt="" width={300} height={300} />
        <h1 className="display">{art}</h1>
        <ul className="perks">
          {PERKS.map((t) => (
            <li key={t}>{t}</li>
          ))}
        </ul>
        <AuthLive />
      </div>
      <div className="auth-form">
        {mode ? (
          <div className="tabs auth-switch" role="tablist" aria-label="Account">
            <Link to="/login" role="tab" aria-selected={mode === 'login'} className="tab-link">
              Log in
            </Link>
            <Link to="/signup" role="tab" aria-selected={mode === 'signup'} className="tab-link">
              Sign up
            </Link>
          </div>
        ) : null}
        <span className="kicker">{kicker}</span>
        <h2>{title}</h2>
        {children}
      </div>
    </main>
  )
}

function Alert({ error, ok }: { error?: string | null; ok?: string | null }) {
  if (error)
    return (
      <p className="error-text" role="alert" style={{ margin: 0 }}>
        {error}
      </p>
    )
  if (ok)
    return (
      <p className="ok-text" role="status" style={{ margin: 0 }}>
        {ok}
      </p>
    )
  return null
}

// ------------------------------------------------------------------ login / signup
export function AuthPage({ mode }: { mode: 'login' | 'signup' }) {
  const { login, signup, accept, user } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<'form' | 'passkey' | null>(null)
  const signingUp = mode === 'signup'

  useEffect(() => {
    if (user) navigate('/arena', { replace: true })
  }, [user])

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (signingUp && password.length < 8) return setError('Password must be at least 8 characters.')
    setBusy('form')
    setError(null)
    try {
      await (signingUp ? signup(email.trim(), password, name.trim()) : login(email.trim(), password))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(null)
    }
  }
  const passkey = async () => {
    setBusy('passkey')
    setError(null)
    try {
      accept(await loginWithPasskey())
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(null)
    }
  }

  return (
    <AuthShell
      mode={mode}
      kicker={signingUp ? 'Create your fan account' : 'Log in'}
      title={signingUp ? 'Take your seat' : 'Welcome back'}
      art={
        signingUp ? (
          <>
            Join the
            <br />
            <span className="l2">crowd.</span>
          </>
        ) : (
          <>
            Back to
            <br />
            <span className="l2">the middle.</span>
          </>
        )
      }
    >
      <form className="stack" onSubmit={submit}>
        {signingUp ? (
          <label className="field">
            <span>Display name</span>
            <input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} autoComplete="nickname" placeholder="Shown in chat and on the leaderboard" />
          </label>
        ) : null}
        <label className="field">
          <span>Email</span>
          <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete={signingUp ? 'email' : 'username webauthn'} inputMode="email" />
        </label>
        <PasswordField id="pw" label="Password" value={password} onChange={setPassword} autoComplete={signingUp ? 'new-password' : 'current-password'} meter={signingUp} />
        {signingUp ? null : (
          <Link to="/forgot" className="hint" style={{ justifySelf: 'end' }}>
            Forgot password?
          </Link>
        )}
        <Alert error={error} />
        <button className="pill brand" disabled={!!busy} style={{ width: '100%' }}>
          {busy === 'form' ? 'Please wait…' : signingUp ? 'Create account' : 'Log in'} <span className="arrow">→</span>
        </button>
      </form>
      {!signingUp && passkeysSupported() ? (
        <>
          <div className="divider">or</div>
          <button className="pill" onClick={passkey} disabled={!!busy} style={{ width: '100%' }}>
            <Icon name="key" /> {busy === 'passkey' ? 'Waiting for your passkey…' : 'Sign in with a passkey'}
          </button>
        </>
      ) : null}
      <p className="muted" style={{ margin: 0 }}>
        {signingUp ? 'Already have an account? ' : 'New here? '}
        <Link to={signingUp ? '/login' : '/signup'}>{signingUp ? 'Log in' : 'Create an account'}</Link>
      </p>
    </AuthShell>
  )
}

// ------------------------------------------------------------------ forgot / reset
export function ForgotPage() {
  const [email, setEmail] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [ok, setOk] = useState<string | null>(null)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const r = await api<{ status: string }>('/api/auth/forgot', { body: { email: email.trim() } })
      setOk(r.status)
    } catch (err) {
      const ae = err as ApiError
      setError(ae.status === 503 ? 'Password reset by email is not configured on this server yet. Please contact the site admin.' : ae.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <AuthShell
      kicker="Account recovery"
      title="Reset your password"
      art={
        <>
          Lost your
          <br />
          <span className="l2">grip?</span>
        </>
      }
    >
      <form className="stack" onSubmit={submit}>
        <p className="muted" style={{ margin: 0 }}>
          Enter your account email. If it exists, we'll send a single-use link that expires in 30 minutes.
        </p>
        <label className="field">
          <span>Email</span>
          <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" inputMode="email" />
        </label>
        <Alert error={error} ok={ok} />
        <button className="pill brand" disabled={busy || !!ok} style={{ width: '100%' }}>
          <Icon name="mail" /> {busy ? 'Sending…' : ok ? 'Check your inbox' : 'Send reset link'}
        </button>
      </form>
      <Link to="/login" className="hint">
        ← Back to log in
      </Link>
    </AuthShell>
  )
}

export function ResetPage() {
  const { accept } = useAuth()
  const token = useMemo(() => new URLSearchParams(location.search).get('token') ?? '', [])
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (password.length < 8) return setError('Password must be at least 8 characters.')
    if (password !== confirm) return setError('The two passwords do not match.')
    setBusy(true)
    setError(null)
    try {
      accept(await api<Session>('/api/auth/reset', { body: { token, password } }))
      navigate('/profile', { replace: true })
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <AuthShell
      kicker="Account recovery"
      title="Choose a new password"
      art={
        <>
          Fresh
          <br />
          <span className="l2">guard.</span>
        </>
      }
    >
      {token.length < 20 ? (
        <>
          <Alert error="This reset link is incomplete. Request a new one." />
          <Link to="/forgot" className="pill">
            Request a new link
          </Link>
        </>
      ) : (
        <form className="stack" onSubmit={submit}>
          <PasswordField id="npw" label="New password" value={password} onChange={setPassword} autoComplete="new-password" meter />
          <PasswordField id="npw2" label="Confirm password" value={confirm} onChange={setConfirm} autoComplete="new-password" />
          <Alert error={error} />
          <button className="pill brand" disabled={busy} style={{ width: '100%' }}>
            {busy ? 'Saving…' : 'Save and sign in'}
          </button>
          <p className="hint" style={{ margin: 0 }}>
            Saving signs out every other session on your account.
          </p>
        </form>
      )}
    </AuthShell>
  )
}

// ------------------------------------------------------------------ profile
type Achievement = { id: string; title: string; description: string; earned: boolean; progress: number; target: number }
type Stats = {
  predictions: number
  settled: number
  pending: number
  exact: number
  close: number
  missed: number
  accuracy: number | null
  points: number
  rank: number | null
  players: number | null
  chatMessages: number
  passkeys: number
  pointsSeries: { label: string; points: number }[]
  history: Prediction[]
  achievements: Achievement[]
}

/** Square-crop and downscale an image file to a small WebP (or JPEG) data URL. */
async function toAvatar(file: File): Promise<string> {
  const bmp = await createImageBitmap(file)
  const side = Math.min(bmp.width, bmp.height)
  const c = document.createElement('canvas')
  c.width = c.height = 192
  c.getContext('2d')!.drawImage(bmp, (bmp.width - side) / 2, (bmp.height - side) / 2, side, side, 0, 0, 192, 192)
  for (const q of [0.85, 0.7, 0.5]) {
    const url = c.toDataURL('image/webp', q)
    const out = url.startsWith('data:image/webp') ? url : c.toDataURL('image/jpeg', q)
    if (out.length < 110_000) return out
  }
  throw new Error('That image is too large.')
}

function PointsChart({ series }: { series: Stats['pointsSeries'] }) {
  if (series.length < 2) return <StateView kind="empty" title="Your points chart appears after two settled overs" />
  const W = 600
  const H = 180
  const max = Math.max(10, ...series.map((s) => s.points))
  const x = (i: number) => 8 + (i / (series.length - 1)) * (W - 16)
  const y = (v: number) => H - 20 - (v / max) * (H - 36)
  const line = series.map((s, i) => `${x(i)},${y(s.points)}`).join(' ')
  const last = series[series.length - 1]
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Cumulative prediction points: ${last.points} after ${series.length} settled overs`}>
      <defs>
        <linearGradient id="pts" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="var(--thr)" stopOpacity=".35" />
          <stop offset="1" stopColor="var(--thr)" stopOpacity="0" />
        </linearGradient>
      </defs>
      <line className="grid" x1="8" x2={W - 8} y1={y(0)} y2={y(0)} />
      <polygon points={`${x(0)},${y(0)} ${line} ${x(series.length - 1)},${y(0)}`} fill="url(#pts)" />
      <polyline points={line} fill="none" stroke="var(--thr)" strokeWidth="3" strokeLinejoin="round" />
      <text x="8" y={H - 4}>
        {series[0].label}
      </text>
      <text x={W - 8} y={H - 4} textAnchor="end">
        {last.label} · {last.points} pts
      </text>
    </svg>
  )
}

function Outcomes({ st }: { st: Stats }) {
  const parts = [
    { k: 'Exact (+10)', v: st.exact, c: 'var(--green)' },
    { k: 'Adjacent (+3)', v: st.close, c: 'var(--gold)' },
    { k: 'Missed', v: st.missed, c: 'var(--red-2)' },
    { k: 'Pending', v: st.pending, c: 'var(--fg-3)' },
  ]
  const total = parts.reduce((a, p) => a + p.v, 0)
  if (!total)
    return (
      <StateView
        kind="empty"
        title="No predictions yet"
        action={
          <Link to="/arena/predict" className="pill sm brand">
            Make your first call
          </Link>
        }
      />
    )
  return (
    <div className="stack">
      <div style={{ display: 'flex', height: 14, borderRadius: 99, overflow: 'hidden', gap: 2 }} role="img" aria-label={parts.map((p) => `${p.k}: ${p.v}`).join(', ')}>
        {parts.map((p) => (p.v ? <span key={p.k} style={{ flex: p.v, background: p.c }} /> : null))}
      </div>
      <div className="legend mono muted">
        {parts.map((p) => (
          <span key={p.k}>
            <i style={{ background: p.c, width: 10, height: 10, borderRadius: 3 }} />
            {p.k} {p.v}
          </span>
        ))}
      </div>
    </div>
  )
}

function Toggle({ label, hint, on, onChange }: { label: string; hint?: string; on: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className="setting">
      <div>
        <div style={{ fontWeight: 600 }}>{label}</div>
        {hint ? <div className="hint">{hint}</div> : null}
      </div>
      <button className="switch" role="switch" aria-checked={on} aria-label={label} onClick={() => onChange(!on)} />
    </div>
  )
}

function Card({ title, accent, aside, children }: { title: string; accent?: string; aside?: ReactNode; children: ReactNode }) {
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

function SecurityCard() {
  const { accept } = useAuth()
  const [cur, setCur] = useState('')
  const [next, setNext] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ error?: string; ok?: string }>({})
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (next.length < 8) return setMsg({ error: 'New password must be at least 8 characters.' })
    setBusy(true)
    setMsg({})
    try {
      accept(await api<Session>('/api/auth/password', { body: { currentPassword: cur, newPassword: next } }))
      setCur('')
      setNext('')
      setMsg({ ok: 'Password changed. Other sessions have been signed out.' })
    } catch (err) {
      setMsg({ error: (err as Error).message })
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="stack" onSubmit={submit}>
      <PasswordField id="cpw" label="Current password" value={cur} onChange={setCur} autoComplete="current-password" />
      <PasswordField id="newpw" label="New password" value={next} onChange={setNext} autoComplete="new-password" meter />
      <Alert error={msg.error} ok={msg.ok} />
      <button className="pill solid" disabled={busy || !cur || !next} style={{ justifySelf: 'start' }}>
        {busy ? 'Saving…' : 'Change password'}
      </button>
    </form>
  )
}

function PasskeysCard({ onChange }: { onChange: () => void }) {
  const [keys, setKeys] = useState<Passkey[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ error?: string; ok?: string }>({})
  const load = () =>
    api<{ passkeys: Passkey[] }>('/api/auth/passkeys')
      .then((r) => setKeys(r.passkeys))
      .catch((e: Error) => setMsg({ error: e.message }))
  useEffect(() => {
    load()
  }, [])
  const add = async () => {
    setBusy(true)
    setMsg({})
    try {
      const ua = navigator.userAgent
      const device = /iPhone|iPad/.test(ua) ? 'iPhone / iPad' : /Android/.test(ua) ? 'Android' : /Mac/.test(ua) ? 'Mac' : /Windows/.test(ua) ? 'Windows' : 'This device'
      await registerPasskey(`${device} passkey`)
      setMsg({ ok: 'Passkey added. You can now sign in without a password.' })
      await load()
      onChange()
    } catch (err) {
      setMsg({ error: (err as Error).message })
    } finally {
      setBusy(false)
    }
  }
  const remove = async (k: Passkey) => {
    if (!window.confirm(`Remove "${k.name ?? 'passkey'}"? You won't be able to sign in with it any more.`)) return
    try {
      await api(`/api/auth/passkeys/${k.id}`, { method: 'DELETE' })
      await load()
      onChange()
    } catch (err) {
      setMsg({ error: (err as Error).message })
    }
  }
  return (
    <div className="stack">
      {!keys ? (
        <div className="skeleton" style={{ height: 48 }} />
      ) : keys.length ? (
        keys.map((k) => (
          <div className="setting" key={k.id}>
            <div className="row" style={{ minWidth: 0 }}>
              <Icon name="key" />
              <div style={{ minWidth: 0 }}>
                <div style={{ fontWeight: 600 }}>{k.name ?? 'Passkey'}</div>
                <div className="hint">
                  Added {k.createdAt ? new Date(k.createdAt).toLocaleDateString() : '—'} · {k.lastUsedAt ? `last used ${new Date(k.lastUsedAt).toLocaleDateString()}` : 'not used yet'}
                </div>
              </div>
            </div>
            <button className="icon-btn" onClick={() => remove(k)} aria-label={`Remove ${k.name ?? 'passkey'}`}>
              <Icon name="trash" />
            </button>
          </div>
        ))
      ) : (
        <p className="hint" style={{ margin: 0 }}>
          No passkeys yet. A passkey lets you sign in with your fingerprint, face or device PIN.
        </p>
      )}
      <Alert error={msg.error} ok={msg.ok} />
      {passkeysSupported() ? (
        <button className="pill" onClick={add} disabled={busy} style={{ justifySelf: 'start' }}>
          <Icon name="key" /> {busy ? 'Follow your device prompt…' : 'Add a passkey'}
        </button>
      ) : (
        <p className="hint">This browser does not support passkeys.</p>
      )}
    </div>
  )
}


const PUSH_TEXT: Record<PushState, string> = {
  checking: 'Checking this device…',
  unsupported: 'This browser cannot receive push notifications.',
  'needs-install': 'On iPhone and iPad, notifications work after you add Krikbuzz to your Home Screen (Share → Add to Home Screen), then open it from there.',
  'no-sw': 'Notifications need the installed or production build of the app (the service worker is not running in this development preview).',
  unconfigured: 'Push notifications are not configured on this server yet.',
  denied: 'Notifications are blocked for this site. Allow them in your browser’s site settings, then come back here.',
  off: 'Get a notification on this device the moment a wicket falls, even when the app is closed.',
  on: 'This device receives alerts. Choose which ones below.',
}

function AlertsCard() {
  const [state, setState] = useState<PushState>('checking')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ error?: string; ok?: string }>({})
  useEffect(() => {
    pushState()
      .then(setState)
      .catch((e: Error) => {
        setState('off')
        setMsg({ error: e.message })
      })
  }, [])
  const run = async (fn: () => Promise<PushState>, ok?: string) => {
    setBusy(true)
    setMsg({})
    try {
      const next = await fn()
      setState(next)
      if (ok && next === 'on') setMsg({ ok })
    } catch (e) {
      setMsg({ error: (e as Error).message })
    } finally {
      setBusy(false)
    }
  }
  const test = async () => {
    setBusy(true)
    setMsg({})
    try {
      const r = await sendTestPush()
      setMsg(r.sent ? { ok: `Test alert sent to ${r.sent} device${r.sent > 1 ? 's' : ''}. It should appear in a few seconds.` } : { error: 'The push service did not accept the test alert. Turn alerts off and on again.' })
    } catch (e) {
      setMsg({ error: (e as Error).message })
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="stack">
      <p className="hint" style={{ margin: 0 }} role="status">
        {PUSH_TEXT[state]}
      </p>
      <div className="wrap-row">
        {state === 'off' ? (
          <button className="pill brand" onClick={() => run(enablePush, 'Wicket alerts are on for this device.')} disabled={busy}>
            <Icon name="bell" /> {busy ? 'Waiting for permission…' : 'Turn on wicket alerts'}
          </button>
        ) : null}
        {state === 'on' ? (
          <>
            <button className="pill" onClick={test} disabled={busy}>
              <Icon name="bell" /> Send a test alert
            </button>
            <button className="pill plain" onClick={() => run(disablePush)} disabled={busy}>
              Turn off on this device
            </button>
          </>
        ) : null}
      </div>
      <Alert error={msg.error} ok={msg.ok} />
    </div>
  )
}

function AppCard() {
  const { canPrompt, installed, iosHint, install } = useInstall()
  const [msg, setMsg] = useState<string | null>(null)
  return (
    <div className="stack">
      <p className="hint" style={{ margin: 0 }}>
        {installed
          ? 'You are using the installed app. The last scorecard you saw stays available offline.'
          : iosHint
            ? 'Install on iPhone or iPad: tap Share, then “Add to Home Screen”.'
            : canPrompt
              ? 'Install Krikbuzz for a full-screen app with an offline scorecard and wicket alerts.'
              : 'Use your browser menu’s “Install app” or “Add to Home screen” option when it appears. The scorecard you last saw is kept for offline viewing.'}
      </p>
      {canPrompt ? (
        <button className="pill brand" style={{ justifySelf: 'start' }} onClick={async () => setMsg((await install()) ? 'Installing…' : 'Install cancelled.')}>
          <Icon name="download" /> Install app
        </button>
      ) : null}
      {msg ? <p className="hint">{msg}</p> : null}
    </div>
  )
}

export function ProfilePage() {
  const { user, ready, logout, update } = useAuth()
  const [theme, setTheme] = useTheme()
  const [fxLevel, setFxLevel] = useCelebrations()
  const [st, setSt] = useState<Stats | null>(null)
  const [stErr, setStErr] = useState<string | null>(null)
  const [name, setName] = useState(user?.name ?? '')
  const [saveMsg, setSaveMsg] = useState<{ error?: string; ok?: string }>({})
  const file = useRef<HTMLInputElement>(null)
  const uid = user?.id
  const loadStats = () => {
    setStErr(null)
    api<Stats>('/api/auth/me/stats')
      .then(setSt)
      .catch((e: Error) => setStErr(e.message))
  }
  useEffect(() => {
    if (uid) loadStats()
  }, [uid])
  const savedName = user?.name
  useEffect(() => {
    if (savedName) setName(savedName)
  }, [savedName])

  if (!ready) return <StateView kind="loading" title="Loading profile" />
  if (!user)
    return (
      <main className="wrap" id="main">
        <StateView
          kind="empty"
          title="You're not logged in"
          action={
            <Link to="/login" className="pill brand">
              Log in
            </Link>
          }
        />
      </main>
    )
  const save = (patch: Parameters<typeof update>[0], ok: string) => {
    setSaveMsg({})
    update(patch)
      .then(() => setSaveMsg({ ok }))
      .catch((e: Error) => setSaveMsg({ error: e.message }))
  }
  const saveName = () => {
    const v = name.trim()
    if (!v) return setName(user.name)
    if (v !== user.name) save({ name: v }, 'Name updated.')
  }
  const pickAvatar = async (f?: File) => {
    if (!f) return
    try {
      save({ avatar: await toAvatar(f) }, 'Photo updated.')
    } catch (e) {
      setSaveMsg({ error: (e as Error).message })
    }
  }
  const prefs: Prefs = user.prefs ?? {}
  const setPref = (k: keyof Prefs, v: boolean) => save({ prefs: { [k]: v } }, 'Preferences saved.')
  const team = user.favoriteTeam ?? ''
  const tiles: [string, string | number, string, string][] = st
    ? [
        ['Rank', st.rank && st.points ? `#${st.rank}` : '—', st.players ? `of ${st.players} players` : '', 'var(--gold)'],
        ['Points', st.points, 'demo match', 'var(--thr)'],
        ['Accuracy', st.accuracy != null ? `${st.accuracy}%` : '—', 'exact calls', 'var(--green)'],
        ['Correct', st.exact, `+${st.close} adjacent`, 'var(--mon)'],
        ['Predictions', st.predictions, `${st.pending} pending`, 'var(--blue)'],
        ['Chat', st.chatMessages, 'messages sent', 'var(--red)'],
      ]
    : []
  return (
    <main className="wrap stack" id="main">
      <section className="profile-hero" style={{ backgroundImage: 'url(/img/stadium.webp)', ['--team' as string]: team ? TEAMS[team].color : 'var(--mon)' }}>
        <div className="who">
          <button className="avatar-edit" onClick={() => file.current?.click()} aria-label="Change profile photo">
            <Avatar name={user.name} src={user.avatar} size={84} />
            <span className="cam" aria-hidden="true">
              <Icon name="camera" size={15} />
            </span>
          </button>
          <input ref={file} type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={(e) => pickAvatar(e.target.files?.[0])} />
          <div style={{ flex: 1, minWidth: 180 }}>
            <span className="kicker" style={{ color: 'rgba(255,255,255,.78)' }}>
              {user.role === 'admin' ? 'Admin' : 'Fan'} · since {new Date(user.createdAt).toLocaleDateString()}
            </span>
            <input
              className="name-edit"
              value={name}
              maxLength={60}
              onChange={(e) => setName(e.target.value)}
              onBlur={saveName}
              onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()}
              aria-label="Display name (edit and press Enter to save)"
            />
            <div className="hint" style={{ color: 'rgba(255,255,255,.75)', overflowWrap: 'anywhere' }}>
              {user.email}
            </div>
          </div>
          {team ? <Crest team={team} size={56} /> : null}
        </div>
        {user.avatar ? (
          <button className="glass-btn" style={{ position: 'absolute', top: 14, right: 14 }} onClick={() => save({ avatar: '' }, 'Photo removed.')}>
            Remove photo
          </button>
        ) : null}
      </section>
      <Alert error={saveMsg.error} ok={saveMsg.ok} />

      {stErr ? (
        <StateView
          kind="error"
          title="Couldn't load your stats"
          action={
            <button className="pill sm" onClick={loadStats}>
              Try again
            </button>
          }
        >
          {stErr}
        </StateView>
      ) : !st ? (
        <div className="skeleton" style={{ height: 90 }} />
      ) : (
        <div className="stat-grid six">
          {tiles.map(([k, v, sub, c]) => (
            <div className="stat" key={k} style={{ ['--tint' as string]: c }}>
              <span>{k}</span>
              <b>{v}</b>
              {sub ? <span className="hint">{sub}</span> : null}
            </div>
          ))}
        </div>
      )}

      <div className="cols">
        <div className="stack">
          <Card title="Performance" accent="var(--thr)">
            {st ? (
              <div className="stack">
                <PointsChart series={st.pointsSeries} />
                <Outcomes st={st} />
              </div>
            ) : (
              <div className="skeleton" style={{ height: 180 }} />
            )}
          </Card>
          <Card title="Achievements" accent="var(--gold)" aside={st ? <span className="mono muted">{st.achievements.filter((a) => a.earned).length}/{st.achievements.length}</span> : null}>
            {st ? (
              <div className="ach-grid">
                {st.achievements.map((a) => (
                  <div key={a.id} className={`ach${a.earned ? ' earned' : ''}`}>
                    <span className="ico" aria-hidden="true">
                      <Icon name={a.earned ? 'trophy' : 'spark'} />
                    </span>
                    <b>{a.title}</b>
                    <small>{a.description}</small>
                    <div className="progress" role="progressbar" aria-label={`${a.title} progress`} aria-valuemin={0} aria-valuemax={a.target} aria-valuenow={a.progress}>
                      <i style={{ width: `${(a.progress / a.target) * 100}%` }} />
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="skeleton" style={{ height: 160 }} />
            )}
          </Card>
          <Card
            title="Prediction history"
            accent="var(--blue)"
            aside={
              <Link to="/arena/predict" className="pill sm">
                Predict →
              </Link>
            }
          >
            {!st ? <div className="skeleton" style={{ height: 120 }} /> : st.history.length ? <PredictionList items={st.history} /> : <StateView kind="empty" title="No predictions yet" />}
          </Card>
        </div>
        <div className="stack">
          <Card title="Favourite team" accent="var(--mon)">
            <div className="team-pick" role="radiogroup" aria-label="Favourite team">
              {Object.entries(TEAMS).map(([code, t]) => (
                <button
                  key={code}
                  role="radio"
                  aria-checked={team === code}
                  style={{ ['--tc' as string]: t.color }}
                  onClick={() => save({ favoriteTeam: team === code ? '' : code }, team === code ? 'Favourite team cleared.' : `${t.name} set as your team.`)}
                >
                  <Crest team={code} size={36} />
                  <span style={{ minWidth: 0 }}>
                    <b>{t.name}</b>
                    <br />
                    <span className="hint">{t.city}</span>
                  </span>
                </button>
              ))}
            </div>
          </Card>
          <Card title="Notifications" accent="var(--thr)">
            <AlertsCard />
          </Card>
          <Card title="Preferences" accent="var(--red)">
            <div className="setting">
              <div>
                <div style={{ fontWeight: 600 }}>Scoreboard celebrations</div>
                <div className="hint">FOUR, SIX and WICKET in the Live Arena · Full is full-screen, Minimal stays in the scoreboard · at most one every 15 s</div>
              </div>
              <div role="radiogroup" aria-label="Scoreboard celebrations" className="tabs">
                {FX_LEVELS.map((l) => (
                  <button key={l} role="radio" aria-checked={fxLevel === l} onClick={() => setFxLevel(l)}>
                    {l}
                  </button>
                ))}
              </div>
            </div>
            <Toggle label="Wicket alerts" hint="Push notification for every wicket" on={prefs.wicketAlerts ?? true} onChange={(v) => setPref('wicketAlerts', v)} />
            <Toggle label="Boundary alerts" hint="Every FOUR and SIX (frequent)" on={prefs.boundaryAlerts ?? false} onChange={(v) => setPref('boundaryAlerts', v)} />
            <Toggle label="Result alerts" hint="When a game finishes" on={prefs.matchAlerts ?? true} onChange={(v) => setPref('matchAlerts', v)} />
            <div className="setting">
              <div style={{ fontWeight: 600 }}>Theme</div>
              <div role="radiogroup" aria-label="Theme" className="tabs">
                {(['system', 'light', 'dark'] as const).map((t) => (
                  <button key={t} role="radio" aria-checked={theme === t} onClick={() => setTheme(t)}>
                    {t}
                  </button>
                ))}
              </div>
            </div>
          </Card>
          <Card title="App" accent="var(--mon)">
            <AppCard />
          </Card>
          <Card title="Change password" accent="var(--blue)">
            <SecurityCard />
          </Card>
          <Card title="Passkeys" accent="var(--green)">
            <PasskeysCard onChange={loadStats} />
          </Card>
          <div className="wrap-row">
            {user.role === 'admin' ? (
              <Link to="/admin" className="pill">
                <Icon name="shield" /> Admin controls
              </Link>
            ) : null}
            <button
              className="pill"
              onClick={() => {
                logout()
                navigate('/')
              }}
            >
              <Icon name="logout" /> Log out
            </button>
          </div>
        </div>
      </div>
    </main>
  )
}

const EVENTS = ['dot', 'single', 'two', 'three', 'four', 'six', 'wicket', 'wide', 'noball', 'bye', 'legbye'] as const

export function AdminPage() {
  const { user, ready } = useAuth()
  const [count, setCount] = useState(1)
  const [busy, setBusy] = useState<string | null>(null)
  const [result, setResult] = useState<{ ok: boolean; text: string; balls?: Ball[] } | null>(null)
  if (!ready) return <StateView kind="loading" title="Checking access" />
  if (!user || user.role !== 'admin')
    return (
      <main className="wrap" id="main">
        <section className="surface pad gate" style={{ ['--accent' as string]: 'var(--red)' }}>
          <StateView
            kind="error"
            title="Admins only"
            action={
              <div className="wrap-row" style={{ justifyContent: 'center' }}>
                <Link to="/arena" className="pill solid sm">
                  Back to Live Arena →
                </Link>
                {user ? null : (
                  <Link to="/login" className="pill sm">
                    Log in
                  </Link>
                )}
              </div>
            }
          >
            This area needs an admin account. Roles are checked by the server on every request, so this page cannot be unlocked from the browser.
          </StateView>
        </section>
      </main>
    )
  const run = async (event?: string) => {
    setBusy(event ?? 'random')
    setResult(null)
    try {
      const r = await api<{ balls: Ball[] }>(`/api/matches/${MATCH_ID}/simulate`, { body: { ...(event ? { event } : {}), count } })
      setResult({ ok: true, text: `Bowled ${r.balls.length} deliver${r.balls.length === 1 ? 'y' : 'ies'}.`, balls: r.balls })
    } catch (e) {
      setResult({ ok: false, text: (e as Error).message })
    } finally {
      setBusy(null)
    }
  }
  return (
    <main className="wrap" id="main">
      <div className="page-head">
        <div>
          <span className="kicker">
            <Icon name="shield" size={14} /> Admin · server-enforced role
          </span>
          <h1>Match controls</h1>
        </div>
      </div>
      <section className="surface pad stack">
        <p className="muted" style={{ margin: 0 }}>
          Bowl deliveries immediately on the live match. They are scored, persisted, commentated and broadcast exactly like normal balls.
        </p>
        <label className="field" style={{ maxWidth: 220 }}>
          <span>Deliveries per click (1–30)</span>
          <input type="number" min={1} max={30} value={count} onChange={(e) => setCount(Math.min(30, Math.max(1, Number(e.target.value) || 1)))} />
        </label>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button className="pill solid" onClick={() => run()} disabled={!!busy}>
            {busy === 'random' ? 'Bowling…' : 'Bowl (natural)'}
          </button>
          {EVENTS.map((ev) => (
            <button key={ev} className="pill sm" onClick={() => run(ev)} disabled={!!busy}>
              {busy === ev ? '…' : `Force ${ev}`}
            </button>
          ))}
        </div>
        {result ? (
          <div role={result.ok ? 'status' : 'alert'}>
            <p className={result.ok ? 'ok-text' : 'error-text'}>{result.text}</p>
            {result.balls ? (
              <div className="chips">
                {result.balls.map((b) => {
                  const c = ballChip(b)
                  return (
                    <span key={b.seq} className="chip" data-k={c.kind} title={b.label}>
                      {c.text}
                    </span>
                  )
                })}
              </div>
            ) : null}
          </div>
        ) : null}
      </section>
    </main>
  )
}
