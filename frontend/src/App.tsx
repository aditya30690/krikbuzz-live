import { Suspense, useEffect } from 'react'
import { ConnectionBanner, ErrorBoundary, StateView, TopBar } from './components/ui'
import { AuthProvider } from './lib/auth'
import { LiveProvider } from './lib/live'
import { usePath } from './lib/router'
import Arena from './pages/Arena'
import { AdminPage, AuthPage, ForgotPage, ProfilePage, ResetPage } from './pages/Account'

// Eager: the landing is the entry page and only 11 KB. Lazy-loading it left the document one
// viewport tall for ~1-3 s on first visit, so the first wheel notch or swipe had nothing to scroll.
import Landing from './pages/Landing'

const TITLES: Record<string, string> = {
  '/': 'Krikbuzz Live · every ball, live',
  '/arena': 'Live Arena · Krikbuzz Live',
  '/arena/stats': 'Match Analytics · Krikbuzz Live',
  '/arena/predict': 'Prediction Arena · Krikbuzz Live',
  '/arena/fans': 'Fan Zone · Krikbuzz Live',
  '/arena/ask': 'Ask the Match · Krikbuzz Live',
  '/login': 'Log in · Krikbuzz Live',
  '/signup': 'Sign up · Krikbuzz Live',
  '/forgot': 'Forgot password · Krikbuzz Live',
  '/reset': 'Reset password · Krikbuzz Live',
  '/profile': 'Profile · Krikbuzz Live',
  '/admin': 'Admin · Krikbuzz Live',
}

function Routes() {
  const path = usePath().replace(/\/+$/, '') || '/'
  useEffect(() => {
    document.title = TITLES[path] ?? 'Krikbuzz Live'
  }, [path])
  if (path === '/')
    return (
      <Suspense fallback={<StateView kind="loading" title="Loading" />}>
        <ErrorBoundary label="The landing page">
          <Landing />
        </ErrorBoundary>
      </Suspense>
    )
  let body
  if (path.startsWith('/arena')) body = <Arena tab={path in TITLES ? path : '/arena'} />
  else if (path === '/login' || path === '/signup') body = <AuthPage mode={path === '/login' ? 'login' : 'signup'} key={path} />
  else if (path === '/forgot') body = <ForgotPage />
  else if (path === '/reset') body = <ResetPage />
  else if (path === '/profile') body = <ProfilePage />
  else if (path === '/admin') body = <AdminPage />
  else
    body = (
      <main className="wrap" id="main">
        <StateView kind="empty" title="Page not found" action={<a className="pill solid" href="/arena">Go to the Live Arena</a>} />
      </main>
    )
  return (
    <div className="page">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <TopBar />
      <ConnectionBanner />
      <ErrorBoundary label="This page" key={path}>
        {body}
      </ErrorBoundary>
    </div>
  )
}

export default function App() {
  return (
    <AuthProvider>
      <LiveProvider>
        <Routes />
      </LiveProvider>
    </AuthProvider>
  )
}
