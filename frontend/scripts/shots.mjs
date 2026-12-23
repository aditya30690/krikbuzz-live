// Visual check without extra dependencies: drives an installed Chromium-based browser
// (Edge/Chrome) headlessly over the DevTools protocol and saves screenshots.
//
//   node scripts/shots.mjs <baseUrl> <outDir> <plan.json>
//
// plan.json: [{ "name": "landing-desktop", "path": "/", "w": 1440, "h": 900, "mobile": false,
//               "scroll": [0, 0.3, 0.75], "wait": 1500, "theme": "dark", "eval": "js",
//               "probe": "js printed as PROBE", "offline": false, "grant": ["notifications"] }]
// Nothing visible opens; the temporary profile lives in <outDir>/profile.
import { spawn } from 'node:child_process'
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'

const [base, outDir, planFile] = process.argv.slice(2)
const plan = JSON.parse(readFileSync(planFile, 'utf8'))
const browsers = [
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  '/usr/bin/google-chrome',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
]
const exe = browsers.find(existsSync)
if (!exe) throw new Error('No Chromium-based browser found')
mkdirSync(outDir, { recursive: true })
const profile = resolve(outDir, 'profile')
const port = 9333
const proc = spawn(exe, [
  '--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
  '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--hide-scrollbars',
  // SHOTS_GPU=1 renders on the real GPU (for performance measurements); default is software GL.
  ...(process.env.SHOTS_GPU ? ['--use-angle=d3d11', '--enable-gpu', '--ignore-gpu-blocklist'] : ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist']),
  'about:blank',
], { stdio: 'ignore' })
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

let wsUrl
for (let i = 0; i < 50 && !wsUrl; i++) {
  await sleep(200)
  try {
    const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()
    wsUrl = list.find((t) => t.type === 'page')?.webSocketDebuggerUrl
  } catch {}
}
const ws = new WebSocket(wsUrl)
await new Promise((r) => (ws.onopen = r))
let id = 0
const pending = new Map()
const logs = []
const swRegs = new Map() // scopeURL -> registrationId (for simulated push delivery)
ws.onmessage = (ev) => {
  const m = JSON.parse(ev.data)
  if (m.method === 'ServiceWorker.workerRegistrationUpdated') for (const r of m.params.registrations) swRegs.set(r.scopeURL, r.registrationId)
  if (m.id && pending.has(m.id)) {
    pending.get(m.id)(m)
    pending.delete(m.id)
  } else if (m.method === 'Runtime.exceptionThrown') logs.push('EXCEPTION ' + (m.params.exceptionDetails.exception?.description ?? m.params.exceptionDetails.text))
  else if (m.method === 'Runtime.consoleAPICalled' && ['error', 'warning'].includes(m.params.type)) logs.push(m.params.type.toUpperCase() + ' ' + m.params.args.map((a) => a.value ?? a.description).join(' '))
}
const send = (method, params = {}) =>
  new Promise((res, rej) => {
    const i = ++id
    pending.set(i, (m) => (m.error ? rej(new Error(`${method}: ${m.error.message}`)) : res(m.result)))
    ws.send(JSON.stringify({ id: i, method, params }))
  })
const evaluate = async (expression) => (await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })).result?.value

await send('Page.enable')
await send('Runtime.enable')
for (const s of plan) {
  await send('Network.enable')
  await send('Network.emulateNetworkConditions', { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1 })
  await send('Emulation.setDeviceMetricsOverride', { width: s.w, height: s.h, deviceScaleFactor: 1, mobile: !!s.mobile })
  await send('Emulation.setCPUThrottlingRate', { rate: s.cpu ?? 1 }) // plan option "cpu": 4 = Lighthouse mobile
  await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: s.reduced ? 'reduce' : 'no-preference' }, { name: 'prefers-color-scheme', value: s.scheme ?? 'light' }] })
  await send('Page.navigate', { url: base + '/favicon.svg' })
  await sleep(400)
  await evaluate(`localStorage.setItem('kb.theme', ${JSON.stringify(s.theme ?? 'light')}); ${s.token ? `localStorage.setItem('kb.token', ${JSON.stringify(s.token)});` : "localStorage.removeItem('kb.token');"} true`)
  const initId = s.init ? (await send('Page.addScriptToEvaluateOnNewDocument', { source: s.init })).identifier : null
  if (s.grant) await send('Browser.grantPermissions', { permissions: s.grant, origin: base })
  // offline: emulate no network for the page (the service worker must serve the shell)
  if (s.offline) await send('Network.emulateNetworkConditions', { offline: true, latency: 0, downloadThroughput: -1, uploadThroughput: -1 })
  await send('Page.navigate', { url: base + s.path })
  await sleep(s.wait ?? 2500)
  if (s.eval) await evaluate(s.eval)
  // until: poll a JS condition (every 100 ms, up to untilMs) and shoot after `after` ms
  if (s.until) {
    const end = Date.now() + (s.untilMs ?? 60000)
    while (Date.now() < end && !(await evaluate(s.until))) await sleep(100)
    await sleep(s.after ?? 0)
  }
  for (const [k, f] of (s.scroll ?? [null]).entries()) {
    if (f !== null) {
      await evaluate(`(() => { const w = document.querySelector('.stage-wrap'); const max = w ? w.offsetHeight - innerHeight : document.body.scrollHeight - innerHeight; scrollTo(0, max * ${f}); })()`)
      await sleep(s.settle ?? 2200)
    }
    if (s.transparent) await send('Emulation.setDefaultBackgroundColorOverride', { color: { r: 0, g: 0, b: 0, a: 0 } })
    const png = s.png || s.transparent
    const shot = await send('Page.captureScreenshot', png ? { format: 'png' } : { format: 'jpeg', quality: 72 })
    if (s.transparent) await send('Emulation.setDefaultBackgroundColorOverride', {})
    const file = join(outDir, `${s.name}${s.scroll ? `-${k}` : ''}.${png ? 'png' : 'jpg'}`)
    writeFileSync(file, Buffer.from(shot.data, 'base64'))
    console.log('saved', file)
    const issues = await evaluate(`(() => {
      const W = document.documentElement.clientWidth, out = []
      if (document.documentElement.scrollWidth > W + 1) out.push('page scrolls horizontally: ' + document.documentElement.scrollWidth + ' > ' + W)
      for (const el of document.querySelectorAll('body *')) {
        const r = el.getBoundingClientRect(), cs = getComputedStyle(el)
        if (!r.width || cs.visibility === 'hidden' || cs.position === 'fixed' || el.closest('.stage,.table-wrap,.tabs,.chips,.celebrate,.cel-full,.over-select,svg')) continue
        if (r.right > W + 1 || r.left < -1) out.push((el.className || el.tagName) + ' x ' + Math.round(r.left) + '..' + Math.round(r.right))
        if (out.length > 6) break
      }
      return out
    })()`)
    if (issues?.length) console.log('LAYOUT', s.name, JSON.stringify(issues))
    if (s.push) {
      // Deliver a push message to the page's service worker exactly as a push service would.
      await send('ServiceWorker.enable')
      await sleep(500)
      const [scope, registrationId] = [...swRegs.entries()].find(([u]) => u.startsWith(base)) ?? []
      if (!registrationId) console.log('PUSH', s.name, 'no service worker registration')
      else await send('ServiceWorker.deliverPushMessage', { origin: new URL(scope).origin, registrationId, data: s.push })
      await sleep(1500)
    }
    if (s.probe) console.log('PROBE', s.name, JSON.stringify(await evaluate(s.probe)))
  }
  if (initId) await send('Page.removeScriptToEvaluateOnNewDocument', { identifier: initId })
}
if (logs.length) console.log('--- console ---\n' + [...new Set(logs)].join('\n'))
// Close the browser while the DevTools socket is still open (never wait more than 3 s).
await Promise.race([send('Browser.close').catch(() => undefined), sleep(3000)])
ws.close()
proc.kill()
for (let i = 0; i < 20; i++) {
  await sleep(500)
  try {
    rmSync(profile, { recursive: true, force: true })
    break
  } catch {} // the browser may still hold files for a moment
}
