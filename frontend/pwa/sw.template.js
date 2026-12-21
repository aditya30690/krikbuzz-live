/* Krikbuzz Live service worker (generated at build time from src/pwa/sw.template.js).
 *
 * - App shell (HTML, JS, CSS, fonts, icons, images) is precached so the app opens offline.
 * - /api and /ws are never cached or intercepted: live data only ever comes from the server.
 *   Offline, the page shows the scorecard it saved itself, clearly labelled as not live.
 * - Push: shows wicket alerts and focuses the arena when one is tapped.
 */
const VERSION = '__VERSION__'
const PRECACHE = __PRECACHE__
const SHELL = `kb-shell-${VERSION}`
const RUNTIME = 'kb-runtime-v1'

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(SHELL)
      .then((c) => c.addAll(PRECACHE))
      .then(() => self.skipWaiting()),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== SHELL && k !== RUNTIME).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  )
})

const isStatic = (url) => /^\/(assets|img|icons)\//.test(url.pathname) || /\.(woff2|svg|png|webp|webmanifest)$/.test(url.pathname)

self.addEventListener('fetch', (event) => {
  const req = event.request
  if (req.method !== 'GET') return
  const url = new URL(req.url)
  if (url.origin !== self.location.origin) return
  if (url.pathname.startsWith('/api/') || url.pathname === '/ws') return // always network

  if (req.mode === 'navigate') {
    // Network first so a deploy is picked up at once; the cached shell when offline.
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res.ok) caches.open(SHELL).then((c) => c.put('/index.html', res.clone()))
          return res
        })
        .catch(() => caches.match('/index.html', { ignoreSearch: true })),
    )
    return
  }

  if (isStatic(url)) {
    // Hashed or versioned files: cache first.
    event.respondWith(
      caches.match(req).then(
        (hit) =>
          hit ||
          fetch(req).then((res) => {
            if (res.ok) {
              const copy = res.clone()
              caches.open(RUNTIME).then((c) => c.put(req, copy))
            }
            return res
          }),
      ),
    )
  }
})

// ---------------------------------------------------------------- push
self.addEventListener('push', (event) => {
  let data = {}
  try {
    data = event.data ? event.data.json() : {}
  } catch {
    data = { title: 'Krikbuzz Live', body: event.data ? event.data.text() : '' }
  }
  event.waitUntil(
    self.registration.showNotification(data.title || 'Krikbuzz Live', {
      body: data.body || '',
      icon: '/icons/icon-192.png',
      badge: '/icons/icon-192.png',
      tag: data.tag || 'kb-alert',
      renotify: true,
      timestamp: Date.now(),
      data: { url: data.url || '/arena' },
    }),
  )
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const target = new URL(event.notification.data?.url || '/arena', self.location.origin).href
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((wins) => {
      const open = wins.find((w) => new URL(w.url).origin === self.location.origin)
      if (open) return open.focus().then((w) => w && 'navigate' in w ? w.navigate(target) : w)
      return self.clients.openWindow(target)
    }),
  )
})
