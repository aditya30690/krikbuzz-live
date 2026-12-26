// End-to-end authentication test in a real headless browser (Edge/Chrome over the DevTools
// protocol, no extra dependencies). Works against local preview or the public HTTPS site:
//
//   node scripts/e2e-auth.mjs <baseUrl> [--mobile]
//
// Creates one account named "E2E Check" (e2e-<time>@example.com). Passkeys use the browser's
// virtual authenticator. Prints PASS/FAIL per check and exits 1 on any failure.
import { spawn } from 'node:child_process'
import { existsSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const base = process.argv[2]?.replace(/\/$/, '')
const mobile = process.argv.includes('--mobile')
if (!base) throw new Error('usage: node scripts/e2e-auth.mjs <baseUrl> [--mobile]')
const exe = ['C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', 'C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome'].find(existsSync)
const profile = mkdtempSync(join(tmpdir(), 'kb-e2e-'))
const port = 9334
const proc = spawn(exe, ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, '--no-first-run', '--disable-extensions', 'about:blank'], { stdio: 'ignore' })
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
let wsUrl
for (let i = 0; i < 50 && !wsUrl; i++) {
  await sleep(200)
  try {
    wsUrl = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find((t) => t.type === 'page')?.webSocketDebuggerUrl
  } catch {}
}
const ws = new WebSocket(wsUrl)
await new Promise((r) => (ws.onopen = r))
let seq = 0
const pending = new Map()
const errors = []
ws.onmessage = (ev) => {
  const m = JSON.parse(ev.data)
  if (m.id && pending.has(m.id)) return pending.get(m.id)(m), pending.delete(m.id)
  if (m.method === 'Runtime.exceptionThrown') errors.push('EXCEPTION ' + (m.params.exceptionDetails.exception?.description ?? m.params.exceptionDetails.text))
  if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') errors.push('CONSOLE ' + m.params.args.map((a) => a.value ?? a.description).join(' '))
}
const send = (method, params = {}) =>
  new Promise((res, rej) => {
    const i = ++seq
    pending.set(i, (m) => (m.error ? rej(new Error(`${method}: ${m.error.message}`)) : res(m.result)))
    ws.send(JSON.stringify({ id: i, method, params }))
  })
const js = async (expr) => {
  const r = await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true })
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text)
  return r.result?.value
}
const until = async (expr, ms = 8000) => {
  for (const end = Date.now() + ms; Date.now() < end; await sleep(150)) if (await js(expr).catch(() => false)) return true
  return false
}
const go = async (path) => {
  await send('Page.navigate', { url: base + path })
  await until('document.readyState === "complete" && !!document.querySelector("#main, .landing")', 15000)
  await sleep(600)
}
// React-controlled inputs need the native setter plus an input event.
const fill = (sel, v) =>
  js(`(() => { const el = document.querySelector(${JSON.stringify(sel)}); if (!el) throw new Error('no ${sel}');
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, ${JSON.stringify(v)});
    el.dispatchEvent(new Event('input', { bubbles: true })); return true })()`)
const click = (text, sel = 'button, a') =>
  js(`(() => { const el = [...document.querySelectorAll(${JSON.stringify(sel)})].find((b) => b.offsetParent && b.textContent.includes(${JSON.stringify(text)}));
    if (!el) throw new Error('no button: ${text}'); el.click(); return true })()`)
const submit = () => js(`(() => { const f = document.querySelector('form'); f.requestSubmit(); return true })()`)
const token = () => js(`localStorage.getItem('kb.token')`)
const loggedIn = () => js(`!!document.querySelector('.user-btn')`)

const results = []
const check = async (name, fn) => {
  try {
    const ok = await fn()
    results.push([ok ? 'PASS' : 'FAIL', name])
  } catch (e) {
    results.push(['FAIL', `${name} (${e.message.split('\n')[0]})`])
  }
}

await send('Page.enable')
await send('Runtime.enable')
await send('Emulation.setDeviceMetricsOverride', mobile ? { width: 390, height: 844, deviceScaleFactor: 3, mobile: true } : { width: 1366, height: 860, deviceScaleFactor: 1, mobile: false })
if (mobile) await send('Emulation.setTouchEmulationEnabled', { enabled: true })
await send('WebAuthn.enable')
await send('WebAuthn.addVirtualAuthenticator', { options: { protocol: 'ctap2', transport: 'internal', hasResidentKey: true, hasUserVerification: true, isUserVerified: true } })

const email = `e2e-${Date.now()}@example.com`
const pw = `Kb-e2e-${Math.random().toString(36).slice(2, 10)}!9`

await go('/signup')
await check('signup: invalid email blocked by the form', async () => {
  await fill('input[type=email]', 'not-an-email')
  await fill('#pw', pw)
  return (await js(`document.querySelector('form').checkValidity()`)) === false
})
await check('signup: short password shows a clear message', async () => {
  await fill('input[type=email]', email)
  await fill('#pw', 'short')
  await submit()
  return until(`document.body.innerText.includes('at least 8 characters')`, 3000)
})
await check('signup: creates the account and signs in', async () => {
  await fill('input[autocomplete=nickname]', 'E2E Check')
  await fill('#pw', pw)
  await submit()
  return (await until(`location.pathname === '/arena' && !!document.querySelector('.user-btn')`, 10000)) && !!(await token())
})
await check('session persists after refresh', async () => {
  await send('Page.reload')
  return until(`!!document.querySelector('.user-btn')`, 10000)
})
await check('profile (protected) shows the signed-in user', async () => {
  await go('/profile')
  if (await until(`document.querySelector('.name-edit')?.value === 'E2E Check'`, 10000)) return true
  throw new Error('main: ' + (await js(`(document.querySelector('main')?.innerText ?? '').replace(/\\s+/g, ' ').slice(0, 160)`)))
})
await check('fan cannot use admin API (403) and /admin shows the gate', async () => {
  const status = await js(`fetch('/api/matches/demo/simulate', { method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + localStorage.getItem('kb.token') }, body: '{"event":"SIX"}' }).then(r => r.status)`)
  await go('/admin')
  return status === 403 && (await js(`!!document.querySelector('.gate')`))
})
await check('passkey: add from the profile', async () => {
  await go('/profile')
  await until(`[...document.querySelectorAll('button')].some(b => b.textContent.includes('Add a passkey'))`)
  await click('Add a passkey')
  const count = `fetch('/api/auth/passkeys', { headers: { Authorization: 'Bearer ' + localStorage.getItem('kb.token') } }).then(r => r.json()).then(r => r.passkeys.length)`
  if (await until(`${count}.then(n => n > 0)`, 10000)) return true
  throw new Error('none registered; page says: ' + (await js(`document.querySelector('[role=alert]')?.innerText ?? '-'`)))
})
await check('logout clears the session (and stays out after refresh)', async () => {
  await js(`document.querySelector('.user-btn').click(), true`)
  await sleep(300)
  await click('Log out', '[role=menuitem]')
  await sleep(500)
  await send('Page.reload')
  await sleep(1500)
  return !(await token()) && !(await loggedIn())
})
await check('visitor opening /profile is asked to log in', async () => {
  await go('/profile')
  return until(`!document.querySelector('.user-btn') && /log in/i.test(document.querySelector('main')?.innerText ?? '')`, 6000)
})
await check('duplicate email is rejected with a message', async () => {
  await go('/signup')
  await fill('input[type=email]', email.toUpperCase())
  await fill('#pw', pw)
  await submit()
  return (await until(`!!document.querySelector('[role=alert]')`, 6000)) && !(await token())
})
await check('wrong password is rejected with a message', async () => {
  await go('/login')
  await fill('input[type=email]', email)
  await fill('#pw', pw + 'x')
  await submit()
  return (await until(`!!document.querySelector('[role=alert]')`, 6000)) && !(await token())
})
await check('login with the right password', async () => {
  await fill('#pw', pw)
  await submit()
  return until(`location.pathname === '/arena' && !!document.querySelector('.user-btn')`, 10000)
})
await check('a corrupted or expired token signs out cleanly (no crash)', async () => {
  // An expired, unsigned token built at runtime (header.payload.'bad'): never a real credential.
  const part = (o) => Buffer.from(JSON.stringify(o)).toString('base64url')
  const fake = `${part({ alg: 'HS256' })}.${part({ sub: 'x', exp: 1 })}.bad`
  await js(`localStorage.setItem('kb.token', '${fake}'), true`)
  await send('Page.reload')
  await sleep(2500)
  return !(await loggedIn()) && (await js(`!!document.querySelector('#main')`))
})
await check('passkey: sign in without a password', async () => {
  await go('/login')
  await click('Sign in with a passkey')
  if (await until(`location.pathname === '/arena' && !!document.querySelector('.user-btn')`, 10000)) return true
  throw new Error('page says: ' + (await js(`document.querySelector('[role=alert]')?.innerText ?? '-'`)))
})
await check('forgot password answers honestly', async () => {
  await js(`localStorage.removeItem('kb.token'), true`)
  await go('/forgot')
  await fill('input[type=email]', email)
  await submit()
  return until(`/sent|check your|not configured|isn.t set up|unavailable/i.test(document.querySelector('main').innerText)`, 8000)
})
await check('no console errors or exceptions', async () => errors.filter((e) => !/Failed to load resource.*(401|403|409|503)/.test(e)).length === 0)

for (const [r, n] of results) console.log(r, n)
const bad = errors.filter((e) => !/Failed to load resource.*(401|403|409|503)/.test(e))
if (bad.length) console.log('ERRORS', JSON.stringify(bad.slice(0, 5)))
console.log('EMAIL', email)
ws.close()
proc.kill()
await sleep(500)
rmSync(profile, { recursive: true, force: true })
process.exit(results.some(([r]) => r === 'FAIL') ? 1 : 0)
