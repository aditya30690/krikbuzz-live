import { Component, useEffect, useRef, useState, type ErrorInfo, type ReactNode } from 'react'
import { useInstall, useOnline } from '../lib/pwa'
import { Avatar, Icon } from './brand'
import { useAuth } from '../lib/auth'
import { game } from '../lib/cricket'
import { useLive } from '../lib/live'
import { Link, usePath } from '../lib/router'
import { useReducedMotion, useTheme } from '../lib/theme'

const GLYPHS = 'ABCDEFGHJKLMNPQRSTUVWXYZ0123456789#%&/'

/** Letters decode in from random glyphs, with a motion-blur ghost trail while running.
 *  The final text holds the layout (no shift); the scramble is painted over it straight
 *  into the DOM, so animating never re-renders React. */
export function Scramble({ text, active = true, delay = 0 }: { text: string; active?: boolean; delay?: number }) {
  const reduced = useReducedMotion()
  const box = useRef<HTMLSpanElement>(null)
  const fx = useRef<HTMLSpanElement>(null)
  useEffect(() => {
    const el = fx.current
    const host = box.current
    if (!el || !host) return
    const done = () => {
      el.textContent = ''
      host.classList.remove('run')
    }
    if (!active || reduced) return done()
    let raf = 0
    let start = 0
    const dur = 650 + text.length * 18
    host.classList.add('run')
    const tick = (now: number) => {
      if (!start) start = now + delay
      const t = (now - start) / dur
      if (t >= 1) return done()
      el.textContent =
        t < 0
          ? text.replace(/\S/g, '\u00a0')
          : [...text].map((c, i) => (c === ' ' || t > (i / text.length) * 0.7 + 0.3 ? c : GLYPHS[Math.floor(Math.random() * GLYPHS.length)])).join('')
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => {
      cancelAnimationFrame(raf)
      done()
    }
  }, [text, active, reduced, delay])
  return (
    <span className="scramble" ref={box}>
      <span className="sr-only">{text}</span>
      <span className="final" aria-hidden="true">
        {text}
      </span>
      <span className="fx" ref={fx} aria-hidden="true" />
    </span>
  )
}

export function StatusDot({ label = true }: { label?: boolean }) {
  const { status, savedAt } = useLive()
  const text = savedAt ? `Saved ${hhmm(savedAt)}` : { live: 'Live', connecting: 'Connecting', reconnecting: 'Reconnecting', offline: 'Offline' }[status]
  return (
    <span className="status-dot mono" data-s={status} role="status" aria-live="polite">
      <i aria-hidden="true" />
      {label ? <span className="label" aria-hidden="true">{text}</span> : null}
      <span className="sr-only">{text}</span>
    </span>
  )
}

/** Real live score from the WebSocket feed. */
export function LiveChip() {
  const { balls, teamName, loading } = useLive()
  const last = balls[balls.length - 1]
  if (loading) return <span className="live-chip skeleton" style={{ width: 200, height: 38 }} aria-label="Loading live score" />
  if (!last) return <span className="live-chip"><StatusDot /> Waiting for the first ball</span>
  const g = game(balls, last.game)
  const tgt = last.innings === 2 && g.target ? ` · need ${Math.max(0, g.target - last.score.runs)}` : ''
  return (
    <span className="live-chip" aria-label={`${teamName(last.battingTeam)} ${last.score.runs} for ${last.score.wickets}`}>
      <StatusDot label={false} />
      {last.battingTeam} <b className="tabular">{last.score.runs}/{last.score.wickets}</b>
      <span className="muted tabular">
        {last.score.overs} ov{tgt}
      </span>
    </span>
  )
}

const hhmm = (t: number) => new Date(t).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })

/** Honest connection state under the header: offline, saved scorecard, or reconnecting. */
export function ConnectionBanner() {
  const online = useOnline()
  const { savedAt, status, balls, loading } = useLive()
  if (loading) return null
  const last = balls[balls.length - 1]
  let text: string | null = null
  if (savedAt) text = `You're offline. Showing the scorecard saved on this device at ${hhmm(savedAt)}. It is not live and updates as soon as you reconnect.`
  else if (!online) text = last ? `You're offline. Scores are paused at ${last.battingTeam} ${last.score.runs}/${last.score.wickets} (${last.score.overs} ov) and will catch up automatically.` : "You're offline. Live scores will load when you reconnect."
  else if (status === 'reconnecting') text = 'Reconnecting to the live feed… missed balls will be replayed in order.'
  if (!text) return null
  return (
    <div className="wrap" style={{ paddingTop: 10 }}>
      <div className={`banner${savedAt || !online ? '' : ' info'}`} role="status" aria-live="polite">
        <Icon name="wifiOff" />
        <span>{text}</span>
      </div>
    </div>
  )
}

export function StateView({ kind, title, children, action }: { kind: 'loading' | 'empty' | 'error'; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="state" role={kind === 'error' ? 'alert' : 'status'}>
      {kind === 'loading' ? <div className="skeleton" style={{ width: 120, height: 10 }} /> : null}
      <div className="mono" style={{ color: kind === 'error' ? 'var(--red-2)' : undefined }}>
        {title}
      </div>
      {children ? <div style={{ maxWidth: 420 }}>{children}</div> : null}
      {action}
    </div>
  )
}

/** A section whose data could not load yet: says what happened, that it retries by itself,
 *  and offers an immediate retry. Never shown once data has loaded. */
export function RetryState({ title, error, retry }: { title: string; error: string; retry: () => void }) {
  return (
    <StateView
      kind="error"
      title={title}
      action={
        <button type="button" className="pill sm" onClick={retry}>
          Retry now
        </button>
      }
    >
      {error} Retrying automatically.
    </StateView>
  )
}

function useOutside<T extends HTMLElement>(open: boolean, close: () => void) {
  const ref = useRef<T>(null)
  useEffect(() => {
    if (!open) return
    const on = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !ref.current?.contains(e.target as Node)) close()
    }
    document.addEventListener('pointerdown', on)
    document.addEventListener('keydown', on)
    return () => {
      document.removeEventListener('pointerdown', on)
      document.removeEventListener('keydown', on)
    }
  }, [open, close])
  return ref
}

const THEME_ICON = { system: 'system', light: 'sun', dark: 'moon' } as const

export function ThemeMenu() {
  const [choice, setChoice] = useTheme()
  const [open, setOpen] = useState(false)
  const ref = useOutside<HTMLDivElement>(open, () => setOpen(false))
  return (
    <div className="menu" ref={ref}>
      <button className="icon-btn" aria-haspopup="menu" aria-expanded={open} aria-label={`Theme: ${choice}`} onClick={() => setOpen((o) => !o)}>
        <Icon name={THEME_ICON[choice]} />
      </button>
      {open ? (
        <div className="menu-pop" role="menu">
          {(['system', 'light', 'dark'] as const).map((c) => (
            <button
              key={c}
              role="menuitemradio"
              aria-checked={choice === c}
              onClick={() => {
                setChoice(c)
                setOpen(false)
              }}
            >
              <Icon name={THEME_ICON[c]} /> {c[0].toUpperCase() + c.slice(1)}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  )
}

/** Keeps one broken panel from blanking the whole page. */
export class ErrorBoundary extends Component<{ children: ReactNode; label?: string }, { error: Error | null }> {
  state = { error: null as Error | null }
  static getDerivedStateFromError(error: Error) {
    return { error }
  }
  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(error, info.componentStack)
  }
  render() {
    if (!this.state.error) return this.props.children
    return (
      <StateView
        kind="error"
        title={`${this.props.label ?? 'This section'} hit a problem`}
        action={
          <button className="pill sm" onClick={() => this.setState({ error: null })}>
            Try again
          </button>
        }
      >
        {this.state.error.message}
      </StateView>
    )
  }
}

function UserMenu() {
  const { user, logout } = useAuth()
  const [open, setOpen] = useState(false)
  const ref = useOutside<HTMLDivElement>(open, () => setOpen(false))
  if (!user)
    return (
      <Link to="/login" className="pill sm">
        Log in
      </Link>
    )
  return (
    <div className="menu" ref={ref}>
      <button className="user-btn" aria-haspopup="menu" aria-expanded={open} aria-label={`Account menu for ${user.name}`} onClick={() => setOpen((o) => !o)}>
        <Avatar name={user.name} src={user.avatar} size={36} />
        <span className="nm">
          {user.name.split(' ')[0]}
          {user.role === 'admin' ? ' · admin' : ''}
        </span>
      </button>
      {open ? (
        <div className="menu-pop" role="menu" onClick={() => setOpen(false)}>
          <Link to="/profile" role="menuitem">
            <Icon name="user" /> Profile
          </Link>
          {user.role === 'admin' ? (
            <Link to="/admin" role="menuitem">
              <Icon name="shield" /> Admin controls
            </Link>
          ) : null}
          <button role="menuitem" onClick={logout}>
            <Icon name="logout" /> Log out
          </button>
        </div>
      ) : null}
    </div>
  )
}

export const ARENA_TABS = [
  { to: '/arena', label: 'Live', icon: 'live' },
  { to: '/arena/stats', label: 'Stats', icon: 'stats' },
  { to: '/arena/predict', label: 'Predict', icon: 'predict' },
  { to: '/arena/fans', label: 'Fans', icon: 'fans' },
  { to: '/arena/ask', label: 'Ask AI', icon: 'ask' },
] as const

export function TopBar({ overlay = false }: { overlay?: boolean }) {
  const path = usePath()
  return (
    <header className={`topbar${overlay ? '' : ' solid'}`}>
      <Link to="/" className="brand" aria-label="Krikbuzz Live home">
        <span className="brand-mark" aria-hidden="true" />
        Krikbuzz<span className="muted">Live</span>
      </Link>
      {overlay ? null : (
        <nav className="nav" aria-label="Main">
          {ARENA_TABS.map((t) => (
            <Link key={t.to} to={t.to} aria-current={path === t.to ? 'page' : undefined}>
              <Icon name={t.icon} size={15} />
              {t.label}
            </Link>
          ))}
        </nav>
      )}
      <div className="top-actions">
        {!overlay ? <StatusDot /> : null}
        <InstallButton />
        <ThemeMenu />
        <UserMenu />
      </div>
    </header>
  )
}

function InstallButton() {
  const { canPrompt, install } = useInstall()
  if (!canPrompt) return null
  return (
    <button className="icon-btn" onClick={() => install()} aria-label="Install the Krikbuzz app" title="Install app">
      <Icon name="download" />
    </button>
  )
}

export function BottomTabs() {
  const path = usePath()
  return (
    <nav className="bottom-tabs" aria-label="Arena sections">
      {ARENA_TABS.map((t) => (
        <Link key={t.to} to={t.to} aria-current={path === t.to ? 'page' : undefined}>
          <Icon name={t.icon} size={19} />
          {t.label}
        </Link>
      ))}
    </nav>
  )
}
