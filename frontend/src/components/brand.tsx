// Team identities (original, fictional) and a tiny inline icon set.
import type { SVGProps } from 'react'

export const TEAMS: Record<string, { name: string; short: string; city: string; color: string; deep: string }> = {
  MON: { name: 'Monsoon Mavericks', short: 'MON', city: 'Konkan Coast', color: 'var(--mon)', deep: 'var(--mon-2)' },
  THR: { name: 'Thar Falcons', short: 'THR', city: 'Thar Desert', color: 'var(--thr)', deep: 'var(--thr-2)' },
}
export const teamColor = (short: string) => TEAMS[short]?.color ?? 'var(--red)'

/** Shield crests: rain and waves for the Mavericks, a falcon over desert sun for the Falcons. */
export function Crest({ team, size = 40, title }: { team: string; size?: number; title?: string }) {
  const id = `crest-${team}`
  const mon = team === 'MON'
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" role="img" aria-label={title ?? TEAMS[team]?.name ?? team} style={{ flex: 'none' }}>
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor={mon ? '#2dd4bf' : '#fbbf24'} />
          <stop offset="1" stopColor={mon ? '#0b5f73' : '#c2410c'} />
        </linearGradient>
      </defs>
      <path d="M32 3 56 11v18c0 15-10 26-24 32C18 55 8 44 8 29V11Z" fill={`url(#${id})`} />
      <path d="M32 3 56 11v18c0 15-10 26-24 32C18 55 8 44 8 29V11Z" fill="none" stroke="rgba(255,255,255,.55)" strokeWidth="1.5" />
      {mon ? (
        <g fill="none" stroke="#fff" strokeLinecap="round" strokeWidth="2.6">
          <path d="M19 40c4-3 7-3 10 0s7 3 10 0 6-3 7-1" />
          <path d="M19 47c4-3 7-3 10 0s7 3 10 0" opacity=".7" />
          <path d="M24 16l-3 8M32 14l-3 9M40 16l-3 8" strokeWidth="2.2" />
        </g>
      ) : (
        <g fill="#fff">
          <circle cx="32" cy="40" r="7" opacity=".35" />
          <path d="M14 28c7-1 12 1 18 7 6-6 11-8 18-7-5 2-9 5-12 10l-6 4-6-4c-3-5-7-8-12-10Z" />
          <path d="M29 22c2-3 6-3 8 0l-3 4h-2Z" />
        </g>
      )}
    </svg>
  )
}

type IconName = 'live' | 'stats' | 'predict' | 'fans' | 'ask' | 'user' | 'eye' | 'eyeOff' | 'key' | 'spark' | 'bell' | 'shield' | 'logout' | 'trophy' | 'mail' | 'check' | 'trash' | 'camera' | 'sun' | 'moon' | 'system' | 'mic' | 'volume' | 'download' | 'share' | 'wifiOff'
const PATHS: Record<IconName, string> = {
  live: 'M12 12m-3 0a3 3 0 1 0 6 0a3 3 0 1 0-6 0M5.6 5.6a9 9 0 0 0 0 12.8M18.4 5.6a9 9 0 0 1 0 12.8M8.5 8.5a5 5 0 0 0 0 7M15.5 8.5a5 5 0 0 1 0 7',
  stats: 'M4 20V10M10 20V4M16 20v-7M22 20H2',
  predict: 'M12 12m-9 0a9 9 0 1 0 18 0a9 9 0 1 0-18 0M12 12m-4 0a4 4 0 1 0 8 0a4 4 0 1 0-8 0M12 3v3M12 18v3',
  fans: 'M21 15a3 3 0 0 1-3 3H8l-5 4V6a3 3 0 0 1 3-3h12a3 3 0 0 1 3 3Z',
  ask: 'M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3M12 17h.01M12 12m-10 0a10 10 0 1 0 20 0a10 10 0 1 0-20 0',
  user: 'M20 21a8 8 0 0 0-16 0M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z',
  eye: 'M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12ZM12 12m-3 0a3 3 0 1 0 6 0a3 3 0 1 0-6 0',
  eyeOff: 'M3 3l18 18M10.6 5.1A10 10 0 0 1 12 5c6.4 0 10 7 10 7a17 17 0 0 1-3.2 4.2M6.6 6.6A17 17 0 0 0 2 12s3.6 7 10 7a9.7 9.7 0 0 0 5.4-1.6M9.9 9.9a3 3 0 0 0 4.2 4.2',
  key: 'M15 7a4 4 0 1 1-4 4M11 11 3 19v2h3l1-1v-2h2v-2h2l1.5-1.5',
  spark: 'M12 3v4M12 17v4M3 12h4M17 12h4M5.6 5.6l2.8 2.8M15.6 15.6l2.8 2.8M18.4 5.6l-2.8 2.8M8.4 15.6l-2.8 2.8',
  bell: 'M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.9 1.9 0 0 0 3.4 0',
  shield: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z',
  logout: 'M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9',
  trophy: 'M8 21h8M12 17v4M7 4h10v5a5 5 0 0 1-10 0ZM17 5h3v2a3 3 0 0 1-3 3M7 5H4v2a3 3 0 0 0 3 3',
  mail: 'M3 5h18v14H3ZM3 6l9 7 9-7',
  check: 'M20 6 9 17l-5-5',
  trash: 'M3 6h18M8 6V4h8v2M6 6l1 15h10l1-15',
  camera: 'M3 7h4l2-3h6l2 3h4v13H3ZM12 13m-4 0a4 4 0 1 0 8 0a4 4 0 1 0-8 0',
  sun: 'M12 12m-4 0a4 4 0 1 0 8 0a4 4 0 1 0-8 0M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4',
  moon: 'M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z',
  system: 'M3 4h18v12H3ZM8 20h8M12 16v4',
  mic: 'M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3ZM19 11a7 7 0 0 1-14 0M12 18v3M8 21h8',
  volume: 'M11 5 6 9H2v6h4l5 4ZM15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14',
  download: 'M12 3v12M7 10l5 5 5-5M5 21h14',
  share: 'M18 5m-3 0a3 3 0 1 0 6 0a3 3 0 1 0-6 0M6 12m-3 0a3 3 0 1 0 6 0a3 3 0 1 0-6 0M18 19m-3 0a3 3 0 1 0 6 0a3 3 0 1 0-6 0M8.6 13.5l6.8 4M15.4 6.5l-6.8 4',
  wifiOff: 'M2 2l20 20M8.5 16.4a5 5 0 0 1 7 0M5 12.9a10 10 0 0 1 5.2-2.7M19 12.9a10 10 0 0 0-2.3-1.6M2 8.8a15 15 0 0 1 4.2-2.6M22 8.8A15 15 0 0 0 10.7 5M12 20h.01',
}

export function Icon({ name, size = 18, ...rest }: { name: IconName; size?: number } & SVGProps<SVGSVGElement>) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...rest}>
      <path d={PATHS[name]} />
    </svg>
  )
}

/** Initials avatar, or the uploaded image. */
export function Avatar({ name, src, size = 36 }: { name: string; src?: string | null; size?: number }) {
  // First letter or digit of each word, so "Kabir (demo)" is KD, not K(; symbols-only names fall back to ?.
  const initials =
    (name.match(/[\p{L}\p{N}][^\s]*/gu) ?? [])
      .map((w) => w[0])
      .join('')
      .slice(0, 2)
      .toUpperCase() || '?'
  let h = 0
  for (const c of name) h = (h * 31 + c.charCodeAt(0)) % 360
  return src ? (
    <img src={src} alt="" width={size} height={size} className="avatar" style={{ width: size, height: size }} />
  ) : (
    <span className="avatar" aria-hidden="true" style={{ width: size, height: size, fontSize: size * 0.38, background: `linear-gradient(135deg, hsl(${h} 70% 52%), hsl(${(h + 50) % 360} 75% 40%))` }}>
      {initials}
    </span>
  )
}
