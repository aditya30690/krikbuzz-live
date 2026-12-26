// Heavy, non-urgent work (the landing's 3D build) waits until the visitor has stopped scrolling,
// touching or typing for a moment. Measured: a scroll started 1.5 s after load ran into the
// build's main-thread tasks (up to 1.2 s), which felt like a frozen page and delayed clicks.
let last = 0
if (typeof window !== 'undefined') {
  const mark = () => {
    last = performance.now()
  }
  for (const ev of ['wheel', 'scroll', 'touchstart', 'touchmove', 'pointerdown', 'keydown'] as const)
    window.addEventListener(ev, mark, { passive: true, capture: true })
}

/** Resolves once there has been no input for `ms` (and always yields to the event loop first). */
export function whenQuiet(ms = 400): Promise<void> {
  return new Promise((resolve) => {
    const check = () => {
      const idle = performance.now() - last
      if (idle >= ms) resolve()
      else setTimeout(check, ms - idle + 16)
    }
    setTimeout(check, 0)
  })
}
