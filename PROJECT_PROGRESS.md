# Krikbuzz Live — Project Progress

> Resume file. Keep short. Update at the end of every phase.

## Status
| Phase | State | Date |
|---|---|---|
| 0 Planning | Approved with corrections | 12-21 |
| 1 Foundation | Done | 12-21 |
| 2 DB/Auth/Security | Next (needs managed Postgres URL) | |
| 3 Simulator/Scoring | — | |
| 4 WS/Replay/Redis | — | |
| 5 Predictions/Leaderboard/Chat | — | |
| 6 AI | — | |
| 7 Cinematic frontend | — | |
| 8 Bonus (push, PWA, voice) | — | |
| 9 Testing/Audit | — | |
| 10 Deploy/Docs/Submit | — | |

## Approved decisions
- Monorepo: `backend/` (FastAPI, venv at `backend/.venv`), `frontend/` (React 19 + Vite 8 + TS, oxlint), `deploy/` (Caddy + compose), `.github/workflows/ci.yml`.
- Same origin: Caddy serves the UI and round-robins `/api` + `/ws` across api1/api2. Vite dev proxy does the same locally (Vite binds `localhost`, not 127.0.0.1).
- JSON conventions: errors `{"detail":...}`; collections `{"matches":[]}`, `{"balls":[]}`, `{"leaderboard":[]}`. **`over` zero-based** (12.3 → over 12, ball 3). `since` → seq > since.
- No local Docker, WSL, Postgres or Redis: use managed services. Compose has a `selfhost` profile as fallback.
- No money spent without approval. Prefer free or student-credit hosting and always-on.
- AI commentary for **every** ball, even with no viewers; batch asynchronously; label template fallbacks.
- Grounding: answers come from a verified structured facts object, not just number matching.
- Every ball must reach **every** client within 1 s (not p95). Handle lost Redis messages (DB gap-fill), reconnect races and restarts.
- Secrets: no default JWT secret; production refuses to start with a weak one; dev uses a random secret per process.

## Reference video design notes (video git-ignored, frames deleted)
- Warm off-white canvas (~#ECEBE7) alternating with near-black panels; one saturated full-bleed colour scene (top-down aerial, colourful cargo) and a fly-through-clouds transition.
- Typography: wide/extended geometric sans, heavy, ALL CAPS, tight leading, 2–3 line stacked headlines, the 2nd/3rd line fading to grey. Tiny monospace labels, small pill buttons, circular scroll indicator.
- Text animation: letters decode/scramble in with motion-blur ghost trails; huge outlined ghost words drifting horizontally behind objects.
- Motion: one persistent hero 3D object carried across sections; camera moves from side profile to top-down; white panels split apart to reveal the next scene.
- Cricket mapping: ball as the hero object (side profile on off-white, then the ball's flight); panels split to reveal a top-down aerial of a floodlit stadium with colourful stands; clouds fly-through into the live arena.
- Fonts (OFL, self-hosted): Archivo variable (wdth 125 / wght 800 for display, normal for body) + one monospace.

## Hosting evaluation (decide by Phase 4; user creates accounts)
- Postgres: Supabase free (500 MB, always on while active) or Neon free (check compute-hour cap under constant writes) or Aiven free. Needs a ball-retention/size plan (~1.2M balls by 31 Jan).
- Redis: Redis Cloud free (30 MB). Upstash free is unsuitable (500K commands a month cap).
- Compute (2 instances, always on): Oracle Always Free VM, or student credits (DigitalOcean / Azure). Free PaaS tiers sleep, which breaks M2.
- AI: verify current Groq and Gemini free quotas in Phase 6; ~28.8K balls a day → batched calls.

## Verified (Phase 1)
- `pytest`: 3 passed (health exact bytes, 405, JSON 404). `ruff check`/`format`: clean. `oxlint`: clean.
- `npm run build`: OK (JS 68 KB gz). Live `curl /api/health` → `{"status":"ok"}` 200, directly and via the Vite proxy.
- Known: Starlette TestClient deprecation warning about httpx (harmless; revisit if it breaks).

## Blockers / needs from user
1. Push to GitHub: create an empty public repo `krikbuzz-live` (no README), then `git remote add origin <url>` + `git push -u origin main`.
2. Before Phase 2: a managed Postgres connection string in `backend/.env` (not committed).

## Next step
Phase 2: schema + Alembic migrations, signup/login (argon2id + JWT), roles, admin seed, auth contract tests.
