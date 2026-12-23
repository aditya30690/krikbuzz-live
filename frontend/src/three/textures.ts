// Procedural textures (no image assets to download): leather, seam, gold stamp, mowed
// grass, pitch, lamp panels and glows are painted on canvases at start-up.
import * as THREE from 'three'

function canvas(w: number, h: number) {
  const c = document.createElement('canvas')
  c.width = w
  c.height = h
  return [c, c.getContext('2d')!] as const
}

// Small deterministic RNG so textures look identical on every load.
export function rng(seed: number) {
  let s = seed >>> 0
  return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296)
}

// Fine grain: a 512 px noise tile blended in overlay mode (128 = no change), instead of a
// per-pixel pass over the whole texture, which cost hundreds of ms at 2048 px.
const tiles = new Map<string, HTMLCanvasElement>()
function grain(ctx: CanvasRenderingContext2D, w: number, h: number, amount: number, seed: number) {
  const key = `${amount}:${seed}`
  let tile = tiles.get(key)
  if (!tile) {
    const S = 512
    const [t, tx] = canvas(S, S)
    const img = tx.createImageData(S, S)
    const r = rng(seed)
    for (let i = 0; i < img.data.length; i += 4) {
      const v = 128 + (r() - 0.5) * amount * 2
      img.data[i] = img.data[i + 1] = img.data[i + 2] = v
      img.data[i + 3] = 255
    }
    tx.putImageData(img, 0, 0)
    tiles.set(key, (tile = t))
  }
  ctx.save()
  ctx.globalCompositeOperation = 'overlay'
  ctx.globalAlpha = 0.5
  ctx.fillStyle = ctx.createPattern(tile, 'repeat')!
  ctx.fillRect(0, 0, w, h)
  ctx.restore()
}

const tex = (c: HTMLCanvasElement, color: boolean) => {
  const t = new THREE.CanvasTexture(c)
  if (color) t.colorSpace = THREE.SRGBColorSpace
  t.anisotropy = 8
  return t
}

/** Equirectangular maps for a cricket ball: colour, bump and roughness. */
export function ballMaps(size: number) {
  const W = size
  const H = size / 2
  const r = rng(7)
  const [c, ctx] = canvas(W, H)
  const [b, bx] = canvas(W, H)
  const [g, gx] = canvas(W, H)

  // Leather: deep red with mottling, lacquer wear and fine grain.
  ctx.fillStyle = '#760b14'
  ctx.fillRect(0, 0, W, H)
  for (let i = 0; i < 520; i++) {
    const x = r() * W
    const y = r() * H
    const rad = (0.01 + r() * 0.06) * W
    const gr = ctx.createRadialGradient(x, y, 0, x, y, rad)
    const dark = r() < 0.55
    gr.addColorStop(0, dark ? 'rgba(45,0,6,0.10)' : 'rgba(178,34,40,0.08)')
    gr.addColorStop(1, 'rgba(0,0,0,0)')
    ctx.fillStyle = gr
    ctx.fillRect(x - rad, y - rad, rad * 2, rad * 2)
  }
  ctx.strokeStyle = 'rgba(235,170,160,0.05)'
  for (let i = 0; i < 90; i++) {
    ctx.lineWidth = 0.5 + r() * 1.5
    ctx.beginPath()
    const x = r() * W
    const y = r() * H
    ctx.moveTo(x, y)
    ctx.lineTo(x + (r() - 0.5) * W * 0.05, y + (r() - 0.5) * H * 0.04)
    ctx.stroke()
  }
  grain(ctx, W, H, 14, 3)

  // Bump: pebbled grain, seam groove and quarter seams.
  bx.fillStyle = '#808080'
  bx.fillRect(0, 0, W, H)
  grain(bx, W, H, 46, 11)
  gx.fillStyle = '#8c8c8c'
  gx.fillRect(0, 0, W, H)
  grain(gx, W, H, 40, 17)

  const seam = H * 0.5
  const band = H * 0.012
  ctx.fillStyle = '#5c070d'
  ctx.fillRect(0, seam - band * 0.5, W, band)
  bx.fillStyle = '#2a2a2a'
  bx.fillRect(0, seam - band * 0.35, W, band * 0.7)
  for (const s of [-1, 1]) {
    bx.fillStyle = '#5a5a5a'
    bx.fillRect(0, seam + s * band * 2.6 - band * 0.4, W, band * 0.8)
  }

  // Quarter seams on each half, offset by 90 degrees, with fine flat stitching.
  const quarter = (x: number, y0: number, y1: number) => {
    ctx.fillStyle = '#62090f'
    ctx.fillRect(x - 1.5, y0, 3, y1 - y0)
    bx.fillStyle = '#3a3a3a'
    bx.fillRect(x - 1.2, y0, 2.4, y1 - y0)
    ctx.fillStyle = 'rgba(230,214,190,0.55)'
    for (let y = y0 + 6; y < y1 - 4; y += H * 0.012) {
      ctx.fillRect(x - 4, y, 3, 1.4)
      ctx.fillRect(x + 1, y + H * 0.006, 3, 1.4)
    }
  }
  quarter(W * 0.25, H * 0.08, seam - band * 4)
  quarter(W * 0.75, seam + band * 4, H * 0.92)

  // Gold foil maker's stamp, slightly worn.
  const stamp = (x: number, y: number, s: number) => {
    const gold = ctx.createLinearGradient(x - s * 4, y, x + s * 4, y)
    gold.addColorStop(0, '#9a7428')
    gold.addColorStop(0.5, '#f3d27a')
    gold.addColorStop(1, '#a37b2c')
    ctx.fillStyle = gold
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.font = `800 ${s}px "Archivo Variable", Arial, sans-serif`
    ctx.fillText('KRIKBUZZ', x, y)
    ctx.font = `600 ${s * 0.42}px "JetBrains Mono Variable", monospace`
    ctx.fillText('LIVE  ·  156 g  ·  T20', x, y + s * 0.9)
    bx.fillStyle = '#5e5e5e'
    bx.font = ctx.font
    bx.textAlign = 'center'
    bx.textBaseline = 'middle'
    bx.font = `800 ${s}px "Archivo Variable", Arial, sans-serif`
    bx.fillText('KRIKBUZZ', x, y)
    gx.fillStyle = '#3d3d3d'
    gx.font = bx.font
    gx.textAlign = 'center'
    gx.fillText('KRIKBUZZ', x, y)
  }
  stamp(W * 0.5, H * 0.34, H * 0.05)
  ctx.globalCompositeOperation = 'destination-out'
  for (let i = 0; i < 700; i++) ctx.fillRect(W * 0.44 + r() * W * 0.12, H * 0.3 + r() * H * 0.09, 1.5, 1.5)
  ctx.globalCompositeOperation = 'source-over'
  // Paint the destination-out holes back with leather colour.
  // Only the stamp's own region can have holes: repaint just that rectangle.
  const hx = Math.floor(W * 0.44) - 2
  const hy = Math.floor(H * 0.3) - 2
  const holes = ctx.getImageData(hx, hy, Math.ceil(W * 0.12) + 4, Math.ceil(H * 0.09) + 4)
  for (let i = 3; i < holes.data.length; i += 4)
    if (holes.data[i] < 255) {
      holes.data[i - 3] = 120
      holes.data[i - 2] = 14
      holes.data[i - 1] = 22
      holes.data[i] = 255
    }
  ctx.putImageData(holes, hx, hy)

  return { map: tex(c, true), bumpMap: tex(b, false), roughnessMap: tex(g, false) }
}

/** Top-down outfield: mowing stripes, 30-yard circle, worn square, boundary vignette. */
export function groundMap(size: number, radiusM: number) {
  const [c, ctx] = canvas(size, size)
  const r = rng(21)
  const m = size / (radiusM * 2) // px per metre
  ctx.fillStyle = '#22652a'
  ctx.fillRect(0, 0, size, size)
  const stripe = 6 * m
  for (let x = 0, i = 0; x < size; x += stripe, i++) {
    ctx.fillStyle = i % 2 ? 'rgba(190,255,150,0.07)' : 'rgba(0,20,0,0.12)'
    ctx.fillRect(x, 0, stripe, size)
  }
  for (let i = 0; i < 900; i++) {
    const x = r() * size
    const y = r() * size
    const rad = (2 + r() * 9) * m
    const gr = ctx.createRadialGradient(x, y, 0, x, y, rad)
    gr.addColorStop(0, r() < 0.5 ? 'rgba(20,60,20,0.10)' : 'rgba(120,170,80,0.07)')
    gr.addColorStop(1, 'rgba(0,0,0,0)')
    ctx.fillStyle = gr
    ctx.fillRect(x - rad, y - rad, rad * 2, rad * 2)
  }
  grain(ctx, size, size, 18, 5)
  const cx = size / 2
  // Square (lighter, worn) and 30-yard circle as dotted white discs.
  ctx.fillStyle = 'rgba(190,200,120,0.12)'
  ctx.fillRect(cx - 12 * m, cx - 14 * m, 24 * m, 28 * m)
  ctx.fillStyle = 'rgba(255,255,255,0.85)'
  for (let a = 0; a < Math.PI * 2; a += Math.PI / 90) {
    ctx.beginPath()
    ctx.arc(cx + Math.cos(a) * 27.4 * m, cx + Math.sin(a) * 27.4 * m, 0.22 * m, 0, Math.PI * 2)
    ctx.fill()
  }
  const v = ctx.createRadialGradient(cx, cx, radiusM * m * 0.6, cx, cx, radiusM * m)
  v.addColorStop(0, 'rgba(0,0,0,0)')
  v.addColorStop(1, 'rgba(0,10,0,0.35)')
  ctx.fillStyle = v
  ctx.fillRect(0, 0, size, size)
  return tex(c, true)
}

/** 20.12 m x 3.05 m pitch with creases and bowlers' footmarks (texture is 1:6.6). */
export function pitchMap() {
  const W = 128
  const H = 840
  const [c, ctx] = canvas(W, H)
  const r = rng(33)
  ctx.fillStyle = '#c9b27c'
  ctx.fillRect(0, 0, W, H)
  for (let i = 0; i < 260; i++) {
    const y = r() < 0.5 ? r() * H * 0.22 : H - r() * H * 0.22
    ctx.fillStyle = `rgba(110,80,40,${0.05 + r() * 0.08})`
    ctx.beginPath()
    ctx.ellipse(W / 2 + (r() - 0.5) * W * 0.6, y, 2 + r() * 6, 2 + r() * 8, r() * 3, 0, Math.PI * 2)
    ctx.fill()
  }
  grain(ctx, W, H, 30, 9)
  const px = H / 20.12
  ctx.fillStyle = 'rgba(255,255,255,0.92)'
  for (const end of [0, 1]) {
    const y0 = end ? H - 1.22 * px : 1.22 * px
    ctx.fillRect(0, y0 - 1.5, W, 3) // popping crease
    const yb = end ? H - 0.02 * px : 0.02 * px
    ctx.fillRect(W * 0.2, yb - 1.5, W * 0.6, 3) // bowling crease
    for (const x of [W * 0.16, W * 0.84]) ctx.fillRect(x - 1.5, end ? H - 2.44 * px : 0, 3, 2.44 * px) // return creases
  }
  return tex(c, true)
}

/** A floodlight head: rows of bright lamps. */
export function lampPanel() {
  const [c, ctx] = canvas(256, 160)
  ctx.fillStyle = '#16171a'
  ctx.fillRect(0, 0, 256, 160)
  for (let y = 0; y < 5; y++)
    for (let x = 0; x < 8; x++) {
      const cx = 18 + x * 31
      const cy = 18 + y * 31
      const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, 14)
      g.addColorStop(0, '#ffffff')
      g.addColorStop(0.45, '#fff2d6')
      g.addColorStop(1, 'rgba(255,220,170,0)')
      ctx.fillStyle = g
      ctx.fillRect(cx - 14, cy - 14, 28, 28)
    }
  return tex(c, true)
}

/** Soft radial sprite used for glows, flashes and dust. */
export function glowSprite() {
  const [c, ctx] = canvas(64, 64)
  const g = ctx.createRadialGradient(32, 32, 0, 32, 32, 32)
  g.addColorStop(0, 'rgba(255,255,255,1)')
  g.addColorStop(0.25, 'rgba(255,255,255,0.55)')
  g.addColorStop(1, 'rgba(255,255,255,0)')
  ctx.fillStyle = g
  ctx.fillRect(0, 0, 64, 64)
  return tex(c, true)
}

/** Advertising LED boards: colourful but soft gradient bands. */
export function boardsMap() {
  const [c, ctx] = canvas(2048, 32)
  const hues = ['#1fb5a6', '#f29a1f', '#c2266f', '#2a4bd7', '#f2d027', '#e9e9e9', '#d6332f', '#2fa65a']
  const seg = 2048 / 24
  for (let i = 0; i < 24; i++) {
    const g = ctx.createLinearGradient(i * seg, 0, (i + 1) * seg, 0)
    g.addColorStop(0, hues[i % hues.length])
    g.addColorStop(1, hues[(i + 3) % hues.length])
    ctx.fillStyle = g
    ctx.fillRect(i * seg, 0, seg, 32)
    ctx.fillStyle = 'rgba(255,255,255,0.75)'
    ctx.font = '800 16px "Archivo Variable", Arial'
    ctx.fillText(i % 2 ? 'KRIKBUZZ LIVE' : 'EVERY BALL LIVE', i * seg + 8, 22)
  }
  return tex(c, true)
}
