// Passkeys (WebAuthn). The server creates the options and verifies every response;
// this file only converts between JSON (base64url) and the browser's ArrayBuffers.
import { api } from './api'
import type { Session } from './auth'

type Json = Record<string, unknown>

const b64uToBuf = (s: string) => {
  const b = atob(s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4))
  return Uint8Array.from(b, (c) => c.charCodeAt(0)).buffer
}
const bufToB64u = (buf: ArrayBuffer | null) =>
  buf ? btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '') : null

export const passkeysSupported = () => typeof window !== 'undefined' && !!window.PublicKeyCredential && !!navigator.credentials

function toJSON(c: PublicKeyCredential): Json {
  const r = c.response as AuthenticatorAttestationResponse & AuthenticatorAssertionResponse
  const response: Json = { clientDataJSON: bufToB64u(r.clientDataJSON) }
  if ('attestationObject' in r && r.attestationObject) {
    response.attestationObject = bufToB64u(r.attestationObject)
    response.transports = r.getTransports?.() ?? []
  } else {
    response.authenticatorData = bufToB64u(r.authenticatorData)
    response.signature = bufToB64u(r.signature)
    response.userHandle = bufToB64u(r.userHandle)
  }
  return { id: c.id, rawId: bufToB64u(c.rawId), type: c.type, response, clientExtensionResults: c.getClientExtensionResults(), authenticatorAttachment: c.authenticatorAttachment }
}

const friendly = (e: unknown) => {
  const name = (e as Error).name
  if (name === 'NotAllowedError') return new Error('Passkey request was cancelled or timed out.')
  if (name === 'InvalidStateError') return new Error('This device already has a passkey for your account.')
  if (name === 'SecurityError') return new Error('Passkeys need HTTPS or localhost on the configured domain.')
  return e as Error
}

export async function registerPasskey(name: string) {
  const { challengeId, options } = await api<{ challengeId: string; options: Json }>('/api/auth/passkeys/register/options', { body: {} })
  const o = options as Json & { user: Json; excludeCredentials?: Json[] }
  const publicKey = {
    ...o,
    challenge: b64uToBuf(o.challenge as string),
    user: { ...o.user, id: b64uToBuf(o.user.id as string) },
    excludeCredentials: (o.excludeCredentials ?? []).map((c) => ({ ...c, id: b64uToBuf(c.id as string) })),
  } as unknown as PublicKeyCredentialCreationOptions
  let cred: PublicKeyCredential
  try {
    cred = (await navigator.credentials.create({ publicKey })) as PublicKeyCredential
  } catch (e) {
    throw friendly(e)
  }
  return api<{ passkey: Passkey }>('/api/auth/passkeys/register/verify', { body: { challengeId, credential: toJSON(cred), name } })
}

export async function loginWithPasskey() {
  const { challengeId, options } = await api<{ challengeId: string; options: Json }>('/api/auth/passkeys/login/options', { body: {} })
  const o = options as Json & { allowCredentials?: Json[] }
  const publicKey = {
    ...o,
    challenge: b64uToBuf(o.challenge as string),
    allowCredentials: (o.allowCredentials ?? []).map((c) => ({ ...c, id: b64uToBuf(c.id as string) })),
  } as unknown as PublicKeyCredentialRequestOptions
  let cred: PublicKeyCredential
  try {
    cred = (await navigator.credentials.get({ publicKey })) as PublicKeyCredential
  } catch (e) {
    throw friendly(e)
  }
  return api<Session>('/api/auth/passkeys/login/verify', { body: { challengeId, credential: toJSON(cred) } })
}

export type Passkey = { id: number; name: string | null; createdAt: string | null; lastUsedAt: string | null }
