// Pre-rendered celebration art. The heavy parts of a full-screen moment (giant extruded
// gradient type and the lit ball) are drawn once, at idle, on CPU-backed canvases and kept as
// decoded images. When a moment plays, the page only moves bitmaps with transform/opacity, so
// the first celebration no longer pays GPU shader compilation or glyph rasterisation mid-air
// (measured: a 0.3-1.7 s frozen frame on a cold browser before this).
export type FxWord = 'FOUR' | 'SIX' | 'WICKET'
const TONES: Record<FxWord, [string, string]> = {
  FOUR: ['#3d5cff', '#9fb2ff'],
  SIX: ['#d89a2b', '#fbe3a6'],
  WICKET: ['#c41c33', '#ff9aa6'],
}
const art = new Map<string, string>()
let started = false

const mix = (hex: string, k: number) => {
  const n = parseInt(hex.slice(1), 16)
  const c = [n >> 16, (n >> 8) & 255, n & 255].map((v) => Math.round(v * k))
  return `rgb(${c.join(',')})`
}

function canvas(w: number, h: number, scale: number) {
  const c = document.createElement('canvas')
  c.width = Math.ceil(w * scale)
  c.height = Math.ceil(h * scale)
  // willReadFrequently keeps the canvas on the CPU: no GPU work while preparing the art
  const ctx = c.getContext('2d', { willReadFrequently: true })
  ctx?.scale(scale, scale)
  return [c, ctx] as const
}

async function keep(key: string, c: HTMLCanvasElement) {
  const blob = await new Promise<Blob | null>((r) => c.toBlob(r))
  if (!blob) return
  const url = URL.createObjectURL(blob)
  const img = new Image()
  img.src = url
  await img.decode().catch(() => undefined)
  art.set(key, url)
}

async function word(w: FxWord, scale: number) {
  const px = 220
  const font = `italic 900 ${px}px "Archivo Variable", "Arial Black", sans-serif`
  const [probe, pctx] = canvas(1, 1, 1)
  void probe
  if (!pctx) return
  pctx.font = font
  ;(pctx as unknown as { fontStretch: string }).fontStretch = 'expanded'
  const width = pctx.measureText(w).width + px * 0.45
  const height = px * 1.3
  const [c, ctx] = canvas(width, height, scale)
  if (!ctx) return
  ctx.font = font
  ;(ctx as unknown as { fontStretch: string }).fontStretch = 'expanded'
  const x = px * 0.2
  const y = px * 0.98
  const [c1, c2] = TONES[w]
  ctx.save() // soft contact shadow
  ctx.shadowColor = 'rgba(0,0,0,0.5)'
  ctx.shadowBlur = 34
  ctx.shadowOffsetY = 20
  ctx.fillStyle = mix(c1, 0.4)
  ctx.fillText(w, x, y + 8)
  ctx.restore()
  for (let i = 9; i >= 1; i--) {
    ctx.fillStyle = mix(c1, 1 - i * 0.055) // extruded depth
    ctx.fillText(w, x, y + i)
  }
  const g = ctx.createLinearGradient(0, y - px * 0.78, 0, y)
  g.addColorStop(0, '#ffffff')
  g.addColorStop(0.38, '#ffffff')
  g.addColorStop(0.64, c2)
  g.addColorStop(1, c1)
  ctx.fillStyle = g
  ctx.fillText(w, x, y)
  await keep(w, c)
}

async function ball(kind: 'FOUR' | 'SIX', scale: number) {
  const s = 96
  const [c, ctx] = canvas(s, s, scale)
  if (!ctx) return
  const glow = kind === 'SIX' ? '255,210,120' : '150,175,255'
  const halo = ctx.createRadialGradient(s / 2, s / 2, 8, s / 2, s / 2, s / 2)
  halo.addColorStop(0, `rgba(${glow},0.55)`)
  halo.addColorStop(1, `rgba(${glow},0)`)
  ctx.fillStyle = halo
  ctx.fillRect(0, 0, s, s)
  const r = 15
  const g = ctx.createRadialGradient(s / 2 - 5, s / 2 - 5, 2, s / 2, s / 2, r)
  g.addColorStop(0, '#ff8a7a')
  g.addColorStop(0.55, '#c0182c')
  g.addColorStop(1, '#5a0710')
  ctx.fillStyle = g
  ctx.beginPath()
  ctx.arc(s / 2, s / 2, r, 0, Math.PI * 2)
  ctx.fill()
  ctx.strokeStyle = 'rgba(255,240,220,0.85)'
  ctx.lineWidth = 2
  ctx.beginPath()
  ctx.arc(s / 2, s / 2, r * 0.68, -0.9, 0.9)
  ctx.stroke()
  await keep(`ball-${kind}`, c)
}

/** Prepare all art once, when the browser is idle. Safe to call repeatedly. */
export function prepareFxArt() {
  if (started || typeof document === 'undefined') return
  started = true
  const run = async () => {
    const scale = Math.min(devicePixelRatio || 1, 2)
    await document.fonts?.load('italic 900 220px "Archivo Variable"').catch(() => undefined)
    for (const w of ['WICKET', 'FOUR', 'SIX'] as const) await word(w, scale)
    await ball('FOUR', scale)
    await ball('SIX', scale)
  }
  const go = () => void run().catch(() => undefined)
  if (typeof requestIdleCallback === 'function') requestIdleCallback(go, { timeout: 3000 })
  else window.setTimeout(go, 1200)
}

export const fxArt = (key: string) => art.get(key)
