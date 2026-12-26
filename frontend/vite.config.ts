import react from '@vitejs/plugin-react'
import { createHash } from 'node:crypto'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { defineConfig, type Plugin } from 'vite'

// In development the Vite server proxies /api and /ws to FastAPI, so the app
// always talks to its own origin, exactly like production behind Caddy.
// Target: VITE_DEV_API if set; else the local backend if it answers /api/health;
// else the hosted API, so `npm run dev` alone never shows a page of 502s.
const LOCAL = 'http://127.0.0.1:8000'
const HOSTED = 'https://krikbuzz-9357.eastasia.cloudapp.azure.com'

async function devApi(): Promise<string> {
  if (process.env.VITE_DEV_API) return process.env.VITE_DEV_API
  try {
    const r = await fetch(`${LOCAL}/api/health`, { signal: AbortSignal.timeout(1500) })
    if (r.ok) return LOCAL
  } catch {
    /* not running */
  }
  console.warn(`\n  No local API at ${LOCAL}: proxying /api and /ws to the hosted API ${HOSTED}\n  (real data; set VITE_DEV_API to override)\n`)
  return HOSTED
}

/** If the API dies mid-session, answer with a JSON detail the UI shows, not a bare 502. */
function explainErrors(target: string) {
  return (proxy: { on(ev: 'error', fn: (err: Error, req: unknown, res: unknown) => void): void }) =>
    proxy.on('error', (_err, _req, res) => {
      const r = res as { headersSent?: boolean; writeHead?: (s: number, h: object) => void; end?: (b: string) => void }
      if (!r.writeHead || r.headersSent) return // a WebSocket socket: the client reconnects by itself
      r.writeHead(502, { 'Content-Type': 'application/json' })
      r.end?.(JSON.stringify({ detail: `Dev proxy cannot reach the API at ${target}. Start the backend, then retry.` }))
    })
}

/** Emits sw.js with the list of files to precache (the app shell). The three.js chunk and
 *  non-Latin font subsets are left to runtime caching, keeping the install small. */
function serviceWorker(): Plugin {
  return {
    name: 'krikbuzz-sw',
    apply: 'build',
    generateBundle(_, bundle) {
      const built = Object.keys(bundle).filter(
        (f) => !f.endsWith('.map') && !/experience-/.test(f) && (!f.endsWith('.woff2') || (/-latin-/.test(f) && !/-latin-ext-/.test(f))),
      )
      const walk = (dir: string, base = ''): string[] =>
        readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(join(dir, e.name), `${base}${e.name}/`) : [`${base}${e.name}`]))
      const pub = walk('public').filter((f) => /\.(webmanifest|png|webp|svg)$/.test(f))
      const files = ['/index.html', ...built.map((f) => `/${f}`), ...pub.map((f) => `/${f}`)]
      const version = createHash('sha256').update(files.join('\n')).digest('hex').slice(0, 12)
      const source = readFileSync('pwa/sw.template.js', 'utf8').replace('__VERSION__', version).replace('__PRECACHE__', JSON.stringify(files))
      this.emitFile({ type: 'asset', fileName: 'sw.js', source })
    },
  }
}

/** Preloads the two Latin web fonts, so text is laid out once in its real face: the fallback's
 *  different metrics made headings re-wrap and shift the page when the fonts swapped in. */
function fontPreload(): Plugin {
  return {
    name: 'krikbuzz-font-preload',
    apply: 'build',
    transformIndexHtml: {
      order: 'post',
      handler(_, ctx) {
        const files = Object.keys(ctx.bundle ?? {}).filter((f) => /(archivo-latin-wdth|jetbrains-mono-latin-wght)-normal-.*\.woff2$/.test(f))
        return files.map((f) => ({ tag: 'link', attrs: { rel: 'preload', as: 'font', type: 'font/woff2', crossorigin: '', href: `/${f}` }, injectTo: 'head' as const }))
      },
    },
  }
}

export default defineConfig(async ({ command }) => {
  const api = command === 'serve' ? await devApi() : LOCAL
  return {
    plugins: [react(), serviceWorker(), fontPreload()],
    server: {
      proxy: {
        '/api': { target: api, changeOrigin: true, configure: explainErrors(api) },
        '/ws': { target: api.replace(/^http/, 'ws'), ws: true, changeOrigin: true },
      },
    },
    build: { sourcemap: false, target: 'es2022' },
  }
})
