import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { LiveChip, Scramble, StatusDot, ThemeMenu } from '../components/ui'
import { useAuth } from '../lib/auth'
import { ballChip, nextOpenOver } from '../lib/cricket'
import { useLive } from '../lib/live'
import { Link } from '../lib/router'
import { whenQuiet } from '../lib/quiet'
import { useReducedMotion } from '../lib/theme'
import type { Experience } from '../three/experience'

const clamp01 = (x: number) => Math.min(1, Math.max(0, x))
const seg = (p: number, a: number, b: number) => clamp01((p - a) / (b - a))
const ease = (t: number) => t * t * (3 - 2 * t)
const lerp = (a: number, b: number, t: number) => a + (b - a) * t

// Reduced motion: no scrubbed motion, the story advances in four still frames.
const snap = (p: number) => (p < 0.18 ? 0 : p < 0.5 ? 0.36 : p < 0.84 ? 0.78 : 1)

function lowPower() {
  const nav = navigator as Navigator & { deviceMemory?: number; connection?: { saveData?: boolean } }
  return window.innerWidth < 760 || (nav.hardwareConcurrency ?? 8) <= 4 || (nav.deviceMemory ?? 8) <= 4 || !!nav.connection?.saveData
}

export default function Landing() {
  const reduced = useReducedMotion()
  const { user } = useAuth()
  const { balls, match } = useLive()
  const wrap = useRef<HTMLDivElement>(null)
  const glHost = useRef<HTMLDivElement>(null)
  const els = useRef<Record<string, HTMLElement | null>>({})
  const exp = useRef<Experience | null>(null)
  const [scene, setScene] = useState(0)
  const [gl, setGl] = useState<'pending' | 'ok' | 'none'>('pending')
  const [posterGone, setPosterGone] = useState(false)
  const [life, setLife] = useState(0)

  const ref = (k: string) => (el: HTMLElement | null) => {
    els.current[k] = el
  }

  // 3D: loaded on demand (code-split), quality chosen for the device. Leaving the page releases
  // the WebGL context and textures at once (pagehide), instead of whenever the browser tears the
  // document down: back-to-back visits otherwise stacked stadiums in GPU memory and crashed the
  // tab. A page restored from the back/forward cache rebuilds the scene.
  useEffect(() => {
    let disposed = false
    const onHide = () => {
      exp.current?.dispose()
      exp.current = null
      setGl('pending')
    }
    const onShow = (e: PageTransitionEvent) => {
      if (e.persisted) setLife((n) => n + 1)
    }
    addEventListener('pagehide', onHide)
    addEventListener('pageshow', onShow)
    // The scene is built on the visitor's first sign of activity (the poster ball stands in
    // until then; on desktop any mouse movement starts it) or at idle: 3 s after load on
    // desktop, ~5 s on phones and low-power devices, so a visitor who leaves at once never pays
    // the ~4 s (throttled) build. A restore or a reload part-way down the story builds at once.
    const wake = ['pointermove', 'pointerdown', 'touchstart', 'wheel', 'keydown', 'scroll'] as const
    let started = false
    let timer = 0
    const begin = () => {
      if (started) return
      started = true
      wake.forEach((ev) => removeEventListener(ev, begin))
      window.clearTimeout(timer)
      build()
    }
    const idle = () => (typeof requestIdleCallback === 'function' ? requestIdleCallback(begin, { timeout: 2000 }) : begin())
    // Parsing three.js and building the scene wait for a pause in scrolling (see lib/quiet).
    const build = () =>
      whenQuiet()
      .then(() => import('../three/experience'))
      .then(async (m) => {
        if (disposed) return
        if (!m.webglAvailable() || !glHost.current) return setGl('none')
        const e = await m.createExperience(glHost.current, { quality: lowPower() ? 'low' : 'high', reduced })
        if (disposed) return e.dispose()
        exp.current = e
        setGl('ok')
        window.dispatchEvent(new Event('scroll'))
      })
      .catch(() => setGl('none'))
    if (life > 0 || window.scrollY > 0) begin()
    else {
      wake.forEach((ev) => addEventListener(ev, begin, { passive: true, once: true }))
      timer = window.setTimeout(idle, lowPower() ? 5000 : 3000)
    }
    return () => {
      disposed = true
      window.clearTimeout(timer)
      wake.forEach((ev) => removeEventListener(ev, begin))
      removeEventListener('pagehide', onHide)
      removeEventListener('pageshow', onShow)
      exp.current?.dispose()
      exp.current = null
    }
  }, [reduced, life])

  // Scroll timeline: one progress value drives the camera and every DOM layer.
  // Layout effect: the layers get their first state before the first paint (no finale flash).
  useLayoutEffect(() => {
    let raf = 0
    const update = () => {
      raf = 0
      const w = wrap.current
      if (!w) return
      const max = w.offsetHeight - window.innerHeight
      const raw = clamp01(-w.getBoundingClientRect().top / Math.max(1, max))
      const p = reduced ? snap(raw) : raw
      exp.current?.setProgress(p)
      const e = els.current
      const set = (k: string, s: Partial<CSSStyleDeclaration>) => e[k] && Object.assign(e[k]!.style, s)
      const heroOut = ease(seg(p, 0.06, 0.2))
      set('hero', { opacity: String(1 - heroOut), transform: `translateY(${-heroOut * 70}px)`, visibility: heroOut >= 1 ? 'hidden' : 'visible' })
      set('label', { opacity: String(1 - heroOut) })
      set('poster', { visibility: p > 0.08 ? 'hidden' : 'visible' })
      set('ghost', { transform: `translateX(${lerp(30, -120, seg(p, 0, 0.5))}vw)`, opacity: String(1 - seg(p, 0.42, 0.5)) })
      const rise = ease(seg(p, 0.1, 0.3))
      const drop = ease(seg(p, 0.44, 0.53))
      const top = window.innerWidth < 760 ? 34 : 42
      set('panel', { transform: `translateY(${lerp(lerp(100, top, rise), 100, drop)}%)`, visibility: rise <= 0 || drop >= 0.97 ? 'hidden' : 'visible' })
      const close = ease(seg(p, 0.46, 0.575))
      const shutterVis = p < 0.6 && close > 0
      const words = String(seg(p, 0.535, 0.57) * (1 - seg(p, 0.585, 0.6)))
      set('stopText', { opacity: words })
      set('sbotText', { opacity: words })
      set('stop', { transform: `translateY(${lerp(-100, 0, close)}%)`, visibility: shutterVis ? 'visible' : 'hidden' })
      set('sbot', { transform: `translateY(${lerp(100, 0, close)}%)`, visibility: shutterVis ? 'visible' : 'hidden' })
      const open = ease(seg(p, 0.6, 0.7))
      const splitVis = p >= 0.6 && open < 1
      set('sleft', { transform: `translateX(${-open * 100}%)`, visibility: splitVis ? 'visible' : 'hidden' })
      set('sright', { transform: `translateX(${open * 100}%)`, visibility: splitVis ? 'visible' : 'hidden' })
      const aerial = seg(p, 0.69, 0.74) * (1 - seg(p, 0.77, 0.8))
      set('aerial', { opacity: String(aerial), visibility: aerial > 0.01 ? 'visible' : 'hidden', transform: `scale(${lerp(1.06, 1, seg(p, 0.69, 0.8))})` })
      const third = seg(p, 0.835, 0.85) * (1 - seg(p, 0.915, 0.93))
      set('third', { opacity: String(third), visibility: third > 0.01 ? 'visible' : 'hidden', transform: `translateY(${(1 - third) * 24}px)` })
      const cloud = seg(p, 0.925, 0.96)
      set('clouds', { opacity: String(cloud), transform: `scale(${lerp(1.8, 1, ease(cloud))})`, visibility: cloud > 0 ? 'visible' : 'hidden' })
      const fin = seg(p, 0.955, 0.985)
      set('finale', { opacity: String(fin), visibility: fin > 0.01 ? 'visible' : 'hidden' })
      const ring = e.ring?.querySelector('circle.prog') as SVGCircleElement | null
      if (ring) ring.style.strokeDashoffset = String(150.8 * (1 - raw))
      const dark = (p > 0.24 && p < 0.47) || (p > 0.62 && p < 0.94)
      e.ring?.style.setProperty('--ring', dark ? '#ecebe7' : p >= 0.94 ? '#0e0e0f' : 'var(--fg)')
      const sc = p < 0.12 ? 0 : p < 0.45 ? 1 : p < 0.62 ? 2 : p < 0.82 ? 3 : p < 0.94 ? 5 : 4
      setScene((s) => (s === sc ? s : sc))
    }
    const onScroll = () => {
      if (!raf) raf = requestAnimationFrame(update)
    }
    update()
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('resize', onScroll)
    return () => {
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', onScroll)
      cancelAnimationFrame(raf)
    }
  }, [reduced])

  const last = balls[balls.length - 1] ?? null
  const open = nextOpenOver(last)
  const recent = balls.slice(-6)
  // The broadcast lower-third during the delivery beat shows the latest real wicket.
  const lastWicket = balls.findLast((b) => b.wicket)
  const replay = () => window.scrollTo({ top: 0, behavior: reduced ? 'auto' : 'smooth' })

  return (
    <div className="landing">
      <a className="skip-link" href="/arena">
        Skip intro
      </a>
      <header className="topbar">
        <Link to="/" className="brand" aria-label="Krikbuzz Live home">
          <span className="brand-mark" aria-hidden="true" />
          Krikbuzz<span className="muted">Live</span>
        </Link>
        <span style={{ marginLeft: 'auto' }} />
        <ThemeMenu />
        {user ? (
          <Link to="/profile" className="pill sm">
            {user.name.split(' ')[0]}
          </Link>
        ) : (
          <Link to="/login" className="pill sm">
            Log in
          </Link>
        )}
      </header>

      <div className="stage-wrap" ref={wrap}>
        <div className="stage">
          <div className="ghost" ref={ref('ghost')} aria-hidden="true">
            Live Arena · Every Ball
          </div>
          <div className="gl" ref={glHost} aria-hidden="true" />
          {gl === 'none' ? <div className="fallback-ball" aria-hidden="true" /> : null}
          {gl !== 'none' && !posterGone ? (
            <img
              className={`poster-ball${gl === 'ok' ? ' out' : ''}`}
              ref={ref('poster') as never}
              src="/img/ball.webp"
              alt=""
              aria-hidden="true"
              width={420}
              height={420}
              fetchPriority="high"
              onTransitionEnd={() => setPosterGone(true)}
            />
          ) : null}

          <div className="hero-label mono" ref={ref('label')}>
            <span>(01) Always-live T20</span>
            <span className="hide-sm">{match?.title ?? 'Loading match…'}</span>
          </div>
          <div className="hero-copy" ref={ref('hero')}>
            <h1 className="display">
              <Scramble text="Every ball." active={scene === 0} />
              <br />
              <span className="l2">
                <Scramble text="Every run." active={scene === 0} delay={120} />
              </span>
              <br />
              <span className="l3">
                <Scramble text="Live." active={scene === 0} delay={240} />
              </span>
            </h1>
            <div className="hero-meta">
              <Link to="/arena" className="pill solid">
                Enter Live Arena <span className="arrow">→</span>
              </Link>
              <LiveChip />
            </div>
          </div>

          <section className="panel-dark" ref={ref('panel')} aria-label="What you can do">
            <div className="head">
              <h2 className="display">
                <Scramble text="The whole match." active={scene === 1} />
                <br />
                <span className="l2">
                  <Scramble text="In your hands." active={scene === 1} delay={150} />
                </span>
              </h2>
              <p className="muted" style={{ margin: 0, maxWidth: 440 }}>
                A delivery every 2.5 seconds, around the clock. Every score, chart and AI answer comes straight from the
                ball-by-ball record.
              </p>
            </div>
            <div className="cards">
              <Link to="/arena" className="card-link">
                <span className="mono muted">01 · Live Arena</span>
                <div>
                  <h3>Live Arena</h3>
                  <p>Score, commentary and broadcast moments.</p>
                </div>
                <div className="chips" aria-label="Last six balls">
                  {recent.map((b) => {
                    const c = ballChip(b)
                    return (
                      <span key={b.seq} className="chip" data-k={c.kind}>
                        {c.text}
                      </span>
                    )
                  })}
                </div>
              </Link>
              <Link to="/arena/predict" className="card-link">
                <span className="mono muted">02 · Predict</span>
                <div>
                  <h3>Prediction Arena</h3>
                  <p>Call the next over: 0-5, 6-10 or 11+.</p>
                </div>
                <span className="mono">{open ? `Over ${open.over + 1}${open.innings === 2 ? ' · 2nd inns' : ''} open →` : 'Next window soon'}</span>
              </Link>
              <Link to="/arena/fans" className="card-link">
                <span className="mono muted">03 · Fan Zone</span>
                <div>
                  <h3>Fan Zone</h3>
                  <p>Chat with every fan watching, moderated live.</p>
                </div>
                <span className="mono">Join the chat →</span>
              </Link>
              <Link to="/arena/ask" className="card-link">
                <span className="mono muted">04 · Ask</span>
                <div>
                  <h3>Ask the Match</h3>
                  <p>Answers only from the recorded data.</p>
                </div>
                <span className="mono">“Who is the top scorer?” →</span>
              </Link>
            </div>
          </section>

          <div className="shutter top" ref={ref('stop')} aria-hidden={scene !== 2}>
            <h2 className="display" ref={ref('stopText')}>
              <Scramble text="A match that" active={scene === 2} />
              <br />
              <span className="l2">
                <Scramble text="never ends." active={scene === 2} delay={150} />
              </span>
            </h2>
          </div>
          <div className="shutter bottom" ref={ref('sbot')} aria-hidden={scene !== 2}>
            <div className="mono muted" style={{ display: 'grid', gap: 6 }} ref={ref('sbotText') as never}>
              <span>{match?.title}</span>
              {last ? (
                <span>
                  Game {last.game} · Innings {last.innings} · Ball #{last.seq.toLocaleString()}
                </span>
              ) : null}
            </div>
          </div>
          <div className="split left" ref={ref('sleft')} aria-hidden="true" />
          <div className="split right" ref={ref('sright')} aria-hidden="true" />

          <div className="aerial-copy" ref={ref('aerial')}>
            <h2 className="display">
              <Scramble text="Under the lights." active={scene === 3} />
              <br />
              <span className="l2">
                <Scramble text="Always." active={scene === 3} delay={160} />
              </span>
            </h2>
            <LiveChip />
            <Link to="/arena" className="pill glass-cta">
              Enter Live Arena <span className="arrow">→</span>
            </Link>
          </div>

          <div className="lower-third" ref={ref('third')} aria-hidden={scene !== 5}>
            <span className="tag">
              <Scramble text="Wicket!" active={scene === 5} />
            </span>
            <span className="body">
              {lastWicket ? (
                <>
                  <b>Latest wicket</b> {lastWicket.wicket!.playerOut.name} · {lastWicket.wicket!.kind} · b {lastWicket.bowler.name} ·{' '}
                  {lastWicket.battingTeam} {lastWicket.score.runs}/{lastWicket.score.wickets} ({lastWicket.score.overs} ov)
                </>
              ) : (
                <>
                  <b>Every delivery</b> tracked ball by ball, live
                </>
              )}
            </span>
          </div>

          <div className="clouds" ref={ref('clouds')} aria-hidden="true" />
          <div className="finale" ref={ref('finale')}>
            <span className="mono muted">
              <StatusDot /> &nbsp;The arena is open
            </span>
            <h2 className="display">
              <Scramble text="Enter the" active={scene === 4} />
              <br />
              <span className="l2">
                <Scramble text="Live Arena." active={scene === 4} delay={140} />
              </span>
            </h2>
            <div className="hero-meta" style={{ justifyContent: 'center', marginTop: 0 }}>
              <Link to="/arena" className="pill solid">
                Enter Live Arena <span className="arrow">→</span>
              </Link>
              {user ? null : (
                <Link to="/signup" className="pill">
                  Create account
                </Link>
              )}
              <button type="button" className="pill" onClick={replay}>
                ↺ Replay intro
              </button>
            </div>
          </div>

          <svg className="scroll-ring" ref={ref('ring') as never} viewBox="0 0 56 56" aria-hidden="true">
            <circle cx="28" cy="28" r="24" stroke="currentColor" opacity="0.2" />
            <circle className="prog" cx="28" cy="28" r="24" stroke="currentColor" strokeDasharray="150.8" strokeDashoffset="150.8" transform="rotate(-90 28 28)" />
            <path d="M28 20v15m-5-5 5 5 5-5" stroke="currentColor" strokeWidth="1.5" fill="none" />
          </svg>
          <Link to="/arena" className="edge-tab">
            Skip intro →
          </Link>
        </div>
      </div>
      <footer className="site-foot mono">
        <span>© Krikbuzz Live · fictional teams, simulated live</span>
        <span>
          <Link to="/arena">Arena</Link> · <Link to="/arena/stats">Stats</Link> · <Link to="/arena/predict">Predict</Link> ·{' '}
          <Link to="/arena/ask">Ask</Link>
        </span>
      </footer>
    </div>
  )
}
