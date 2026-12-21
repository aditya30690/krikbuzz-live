// Web Push for wicket alerts. The browser subscribes with the server's VAPID public key and
// the subscription is stored for the signed-in fan. What gets sent follows the account
// preferences (wicketAlerts, boundaryAlerts, matchAlerts).
import { api, ApiError } from './api'
import { isIOS, isStandalone } from './pwa'

export type PushState = 'checking' | 'unsupported' | 'needs-install' | 'no-sw' | 'unconfigured' | 'denied' | 'off' | 'on'

const supported = () => 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window

const keyBytes = (b64u: string) => {
  const s = atob(b64u.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((b64u.length + 3) % 4))
  return Uint8Array.from(s, (c) => c.charCodeAt(0))
}

async function registration(): Promise<ServiceWorkerRegistration | null> {
  if (!('serviceWorker' in navigator)) return null
  const reg = await navigator.serviceWorker.getRegistration()
  return reg ? navigator.serviceWorker.ready : null
}

export async function pushState(): Promise<PushState> {
  if (!supported()) return isIOS() && !isStandalone() ? 'needs-install' : 'unsupported'
  const reg = await registration()
  if (!reg) return 'no-sw'
  try {
    await api('/api/push/key')
  } catch (e) {
    if ((e as ApiError).status === 503) return 'unconfigured'
    throw e
  }
  if (Notification.permission === 'denied') return 'denied'
  const sub = await reg.pushManager.getSubscription()
  return sub && Notification.permission === 'granted' ? 'on' : 'off'
}

export async function enablePush(): Promise<PushState> {
  const perm = await Notification.requestPermission()
  if (perm !== 'granted') return perm === 'denied' ? 'denied' : 'off'
  const reg = await registration()
  if (!reg) return 'no-sw'
  const { publicKey } = await api<{ publicKey: string }>('/api/push/key')
  let sub = await reg.pushManager.getSubscription()
  // A subscription made with an older server key cannot receive our messages.
  const old = sub?.options.applicationServerKey
  if (sub && old && btoa(String.fromCharCode(...new Uint8Array(old))) !== btoa(String.fromCharCode(...keyBytes(publicKey)))) {
    await sub.unsubscribe()
    sub = null
  }
  try {
    sub ??= await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(publicKey) })
  } catch (e) {
    const err = e as Error
    if (err.name === 'AbortError' || err.name === 'NotAllowedError')
      throw new Error('This browser could not register with its push service. Check your connection, or try Chrome, Edge, Firefox or Safari.')
    throw err
  }
  await api('/api/push/subscriptions', { body: sub.toJSON() })
  return 'on'
}

export async function disablePush(): Promise<PushState> {
  const reg = await registration()
  const sub = await reg?.pushManager.getSubscription()
  if (sub) {
    await api('/api/push/unsubscribe', { body: { endpoint: sub.endpoint } }).catch(() => undefined)
    await sub.unsubscribe()
  }
  return 'off'
}

/** After sign-in: if this browser already has a subscription, attach it to the account. */
export async function syncPush() {
  if (!supported() || Notification.permission !== 'granted') return
  const sub = await (await registration())?.pushManager.getSubscription()
  if (sub) await api('/api/push/subscriptions', { body: sub.toJSON() }).catch(() => undefined)
}

export const sendTestPush = () => api<{ sent: number; failed: number; removed: number }>('/api/push/test', { body: {} })
