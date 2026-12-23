import react from '@vitejs/plugin-react'
import { createHash } from 'node:crypto'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { defineConfig, type Plugin } from 'vite'

// In development the Vite server proxies /api and /ws to FastAPI, so the app
// always talks to its own origin, exactly like production behind Caddy.
const api = process.env.VITE_DEV_API ?? 'http://127.0.0.1:8000'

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

export default defineConfig({
  plugins: [react(), serviceWorker(), fontPreload()],
  server: {
    proxy: {
      '/api': api,
      '/ws': { target: api.replace(/^http/, 'ws'), ws: true },
    },
  },
  build: { sourcemap: false, target: 'es2022' },
})
