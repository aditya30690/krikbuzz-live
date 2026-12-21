// Voice for Ask the Match, using the browser's built-in Web Speech API (no dependency).
// Recognition is available in Chrome, Edge, Safari and Samsung Internet; Firefox does not
// ship it, so the mic button is hidden there and typing still works.
import { useCallback, useEffect, useRef, useState } from 'react'

type Rec = {
  lang: string
  interimResults: boolean
  continuous: boolean
  maxAlternatives: number
  start: () => void
  stop: () => void
  abort: () => void
  onresult: ((e: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null
  onerror: ((e: { error: string }) => void) | null
  onend: (() => void) | null
}
type RecCtor = new () => Rec

const Ctor = (): RecCtor | undefined => {
  const w = window as unknown as { SpeechRecognition?: RecCtor; webkitSpeechRecognition?: RecCtor }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition
}
export const voiceSupported = () => typeof window !== 'undefined' && !!Ctor() && window.isSecureContext
export const speechOutSupported = () => typeof window !== 'undefined' && 'speechSynthesis' in window

const ERRORS: Record<string, string> = {
  'not-allowed': 'Microphone access is blocked. Allow it in your browser’s site settings, then try again.',
  'service-not-allowed': 'Voice input is turned off in this browser.',
  'no-speech': 'Didn’t catch that. Tap the mic and ask again.',
  'audio-capture': 'No microphone was found.',
  network: 'The speech service needs an internet connection.',
  'language-not-supported': 'Voice input does not support this language here.',
}

/** Listen once; interim text streams into `onText`, the final transcript goes to `onFinal`. */
export function useVoice(onText: (t: string) => void, onFinal: (t: string) => void) {
  const [listening, setListening] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const rec = useRef<Rec | null>(null)
  const cb = useRef({ onText, onFinal })
  useEffect(() => {
    cb.current = { onText, onFinal }
  })
  useEffect(() => () => rec.current?.abort(), [])

  const start = useCallback(() => {
    const C = Ctor()
    if (!C) return setError('Voice input is not supported in this browser. You can still type.')
    rec.current?.abort()
    const r = new C()
    r.lang = /^en\b/i.test(navigator.language) ? navigator.language : 'en-IN'
    r.interimResults = true
    r.continuous = false
    r.maxAlternatives = 1
    let finalText = ''
    r.onresult = (e) => {
      let interim = ''
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i]
        if (res.isFinal) finalText += res[0].transcript
        else interim += res[0].transcript
      }
      cb.current.onText((finalText + interim).trim())
    }
    r.onerror = (e) => {
      if (e.error !== 'aborted') setError(ERRORS[e.error] ?? `Voice input failed (${e.error}).`)
    }
    r.onend = () => {
      setListening(false)
      rec.current = null
      if (finalText.trim()) cb.current.onFinal(finalText.trim())
    }
    rec.current = r
    setError(null)
    setListening(true)
    try {
      r.start()
    } catch {
      setListening(false)
      setError('Voice input could not start. Try again.')
    }
  }, [])

  const stop = useCallback(() => rec.current?.stop(), [])
  return { listening, error, start, stop, clearError: () => setError(null) }
}

export function speak(text: string) {
  if (!speechOutSupported()) return
  speechSynthesis.cancel()
  const u = new SpeechSynthesisUtterance(text)
  u.lang = /^en\b/i.test(navigator.language) ? navigator.language : 'en-IN'
  u.rate = 1.02
  speechSynthesis.speak(u)
}
export const stopSpeaking = () => speechOutSupported() && speechSynthesis.cancel()
