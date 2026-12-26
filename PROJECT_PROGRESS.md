# Krikbuzz Live — Project Progress

> Resume file. Keep short. Update at the end of every phase.

## Status
| Phase | State | Date |
|---|---|---|
| 0 Planning | Approved with corrections | 12-21 |
| 1 Foundation | Done | 12-21 |
| 2 DB/Auth/Security | Done | 12-21 |
| 3 Simulator/Scoring | Done | 12-21 |
| 4 WS/Replay/Redis | Done | 12-21 |
| 5 Predictions/Leaderboard/Chat | Done | 12-21 |
| 6 AI | Done | 12-21 |
| 7 Cinematic frontend + accounts | Done | 12-21 |
| 8 Bonus (push, PWA, voice) | Done | 12-21 |
| 9 Testing/Audit + final polish | Done | 12-23 |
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

## Phase 2 facts (for resuming)
- DB: Neon Postgres 18 (Singapore), **direct** endpoint (pooled `-pooler` URLs are rejected at startup). Schema `krikbuzz`. Alembic head `0001` (users).
- `db.py` normalises pasted URLs (postgres:// to asyncpg, strips sslmode/channel_binding), TLS verify-full, pins search_path via an autocommitted SET on connect.
- Tests: real Postgres in throwaway schema `test_<hex>` (dropped after); CI uses a postgres:16 service. Use `PYTHONUTF8=1` for Python scripts editing docs (Windows cp1252).
- Dev server: `backend/.venv/Scripts/python -m uvicorn app.main:app --port 8000 --reload --reload-dir app`. Restart after editing `.env`. On Windows, kill orphaned `spawn_main` workers if a stale config is served.

## Phase 3 facts
- Engine `app/cricket/engine.py` (pure), rosters `teams.py` (fictional), JSON views `views.py` (ball message shared by REST and WS), `simulator.py` (lease leader, fixed-rate 2.5 s, RNG seeded `demo:seq`).
- Alembic head `0002`. Tables: matches (demo seeded), match_state (lock point + lease), games, balls.
- Simulator listeners (`sim.listeners`) are the hook for the Phase 4 Redis/WS fan-out. `/simulate` bowls from any instance via the same locked transaction.
- Dev server runs WITHOUT --reload (Windows orphan workers); restart after code/.env changes by stopping the uvicorn process tree. While it runs, it is the simulator leader writing to Neon every 2.5 s.

## Phase 4 facts
- `app/realtime/bus.py` (LocalBus / RedisBus, HMAC-signed, channel `krikbuzz:events`), `hub.py` (dedupe, DB refill, watchdog), `routes/ws.py` (handoff), `frontend/src/lib/liveFeed.ts` (reconnect/backoff, seq dedupe, REST gap fill).
- Dev `.env`: SIMULATOR_IDLE_PAUSE_SECONDS=300 (prod must be 0). Stop backends when idle; Neon suspends after ~5 min without queries.
- Windows: venv python.exe is a launcher with a child process; stop both (filter by command line `Krikbuzz-Live\backend\.venv*uvicorn`).
- Load test: `backend/scripts/loadtest.py`.

## Phase 5 facts
- Alembic head `0003` (predictions, chat_messages). Services: `app/services/predictions.py` (window, settle, leaderboard), `ratelimit.py`, `moderation.py` (layer 1). Settlement runs inside `Simulator.bowl`; ball msgs carry `overSummary`; main publishes `{"type":"leaderboard"}` after each over.
- Redis channel `krikbuzz:<schema>:events`, limiter keys `krikbuzz:<schema>:rl:*` (tests isolated).

## Phase 6 facts
- Alembic head `0004` (commentary, innings_summaries). Code in `app/ai/` (llm, commentary, facts, ask, summary), `app/routes/ai.py`, AI layer in `services/moderation.py`. Simulator: `annotate` hook inside the ball transaction, `snapshot` after commit, `ts` stamped after commit.
- Groq: 100 RPD + 8K TPM per model (headers). Commentary BATCH 90 → ~384 calls/day; Groq covers ~190, Gemini the rest, else labelled templates. Tests blank the AI keys.

## Phase 7 facts
- Alembic head `0005` (users.token_version/avatar/favorite_team/prefs, password_resets, passkeys, auth_challenges). New routes: `routes/account.py` (PATCH /api/auth/me, /password, /forgot, /reset, /me/stats), `routes/passkeys.py` (WebAuthn via `webauthn` 3.1). JWT carries `ver`; bumping `token_version` revokes old sessions.
- Email: `services/mailer.py` (SMTP). Not configured locally → /forgot answers 503 honestly. Keys in `.env.example`.
- Frontend: React 19 + three.js landing (`src/three/`), pages in `src/pages/`, design system in `src/index.css` (mobile-first). Stills rendered from our own 3D scene: `public/img/{stadium,aerial,ball}.webp` (205 KB total). `scripts/shots.mjs` = headless Edge screenshots + overflow + link-click probe (output in git-ignored `.tmp/`).

## Phase 8 facts
- Alembic head `0006` (push_subscriptions). VAPID keys generated into `backend/.env` (subject placeholder `mailto:noreply@example.com`; set a real contact for production). Routes `routes/push.py`, sender `services/webpush.py`, dispatcher `services/alerts.py` (simulator listener).
- Frontend: `lib/pwa.ts` (SW registration in production builds only, install prompt, online state), `lib/push.ts`, `lib/speech.ts`; `pwa/sw.template.js` + Vite plugin emits `dist/sw.js`. Test the PWA with `vite preview` (port 4173), not the dev server.

## Phase 9 facts
- Landing: Scramble paints into the DOM over a reserved copy of the final text (no React render per frame, no layout shift). 3D: build split with yields, ball maps 1536 px (was 2048), grain is a tiled overlay (no full-texture pixel loops), stamp repaint limited to its rectangle, shaders pre-compiled with `compileAsync`, adaptive pixel ratio (0.75…cap from 1.5 s frame averages), paused when off-screen or tab hidden. New beat p 0.79–0.93: broadcast camera behind the bowler, scrubbed delivery with trail, stumps knocked and bails flying, close-up; lower-third shows the latest real wicket. Replay intro on the finale.
- Celebrations: one controller in `components/arena.tsx` (`useCelebration`): Full 1.4 s band + particles, Minimal 1.1 s band (default), Off; 13 s cooldown with a compact chip inside it (wicket chip outranks boundary chip); handled seq kept in sessionStorage so refresh/reconnect/duplicates never replay; only on the main /arena scoreboard. Stored as `prefs.celebrations` + new boolean key `celebrationsFull` (API prefs stay boolean).
- Arena insights (`components/insights.tsx`, real data only): momentum (last 3 overs vs innings rpo, last 6 overs bars), partnership/best stand (from fall of wickets), boundaries, top 3 batters/bowlers this game, recent wickets, latest boundaries, previous game result from the server's running score on its innings-end balls. Commentary in a scroll box; summaries collapsible (2 shown, View all). Also on the Predict tab.
- CLS fixes: scoreboard loading placeholder sized to measured loaded heights (368/397/638 px).

## Phase 9 (continued) facts
- Landing timeline 820vh → 400vh (wheel notches to the end at 1440×900: ~65 → 27; phone ~25 swipes-worth of 100 px), 3D smoothing 143 ms → 50 ms time constant. Opening flash fixed (timeline applied in a layout effect before first paint; later layers hidden by default). Poster ball image holds the hero until WebGL is ready. Stadium textures/GPU state warmed by one hidden render during idle; delivery parts compiled up front; shadow maps re-rendered only when casters move; backdrop blurs removed from layers over the canvas; DPR adaptation with hysteresis. Crowd recoloured in team supporter blocks with muted neutrals.
- Auth pages: live score strip (real feed), Log in / Sign up switch, perks list; headline sized to its column. Admin gate is a proper card with a way back.

## Phase 9 (final redesign) facts
- Celebrations: Full (default) is a 1.8 s full-screen broadcast moment portalled to `<body>`, `pointer-events: none`, transform/opacity only: FOUR blue with the ball skimming to the rope, SIX gold light beams with the ball arcing into the lights, WICKET red with SVG stumps knocked back and bails flying. Minimal = band inside the scoreboard (1.1 s). Off. One full moment per 15 s; inside the cooldown a compact scoreboard chip (a wicket chip is never replaced by a boundary). Only the main Live Arena scoreboard; never for history, replays, reconnect catch-up, refreshes (last seq in sessionStorage) or hidden tabs. Reduced motion: fade only, no ball flight.
- Predictions: live lock countdown (legal balls until the over's first ball × 2.5 s), scoring chips, accuracy row (points, exact · near, %), podium for the top 3 when there are ≥ 3 players.
- Fan Zone: unread badge + jump to latest (reading position kept), reply (@name), quick emoji inserts. Emoji are sent as message text: reaction counts are not stored, so none are shown.
- Ask: questions grouped by category (compact chips under 600 px so nothing scrolls inside the box), Copy answer, conversation kept for the tab session (last 20), Clear.
- "Simulated demo" chip on the scoreboard; stadium atmosphere at the top of every page (fades out, scrolls with the page).
- Fixes found by browser QA: the landing now releases WebGL on `pagehide` (back-to-back landing visits crashed the headless tab on the 7th); Ask empty state no longer needs inner scrolling at 320 px; invalid `font` shorthand on Ask chips.
- Reliability (no deployment): ordered listener worker so a slow Redis publish cannot delay the next ball; leaderboard push off the hot path; slow-tick log with DB time; AI commentary batches of 120 balls (~288 LLM calls/day); `deploy/docker-compose.yml` with co-located Postgres + Redis and `deploy/backup.sh` (prepared, not deployed).

## Verified
- 27 Dec QA pass (production, 3db3603): hostile API probe 81/81 (signup validation incl. role injection, case-insensitive duplicate 409, identical 401 for wrong password and unknown user, login brute force 429 after 10, tampered / alg-none / wrong-scheme tokens 401, password change revokes old sessions, profile validation incl. avatar type, reset bad token 400, fan/anon simulate 403/401, unknown match 404 on every route, since/limit bounds 422, chat empty/blank/281/anon, prediction bounds 422, ask bounds, malformed JSON and 2 MB body 422, HSTS/nosniff/no Server header, no CORS for foreign origins, /.env and /.git not served, WebSocket unknown match 4404 / bad since 4400, replay from 0 strictly increasing, junk client frames survived). Moderation set on production: 1/10 benign blocked before ('<script>…</script> nice shot' as hate), 0/10 after the fix; 4/4 abusive blocked before and after. Sweep 12 routes x phone/tablet/desktop x light/dark = 72 loads: 0 exceptions, 0 console errors, 0 overflow, 0 error text. Signed-in UI: chat message sent and shown, prediction locked via the panel, profile stats render. Browser offline 12 s: banner 'Scores are paused at … and will catch up automatically', score equal to the API within 3 s of reconnecting. WebSocket 60 clients 45 s 12 reconnects PASS. Cadence: no gap above 2.8 s since 17:08 UTC 26 Dec across 4 rolling deploys; 0 duplicate / 0 missing seq. Backend 472 passed (the email-not-configured test now pins its own settings, independent of a developer's .env). 17 QA accounts and their data removed.
- 27 Dec (production, 5f903e0): 'scroll twice before the page responds' root cause: on a first visit the app root was empty until the main bundle arrived (~2 s from East Asia), plus a lazy 11 KB landing chunk, so the page was one screen tall and the first wheel notch had nothing to scroll. Fixed by loading the landing eagerly and a static first-paint shell in index.html (hero + full story height). Measured with 300 ms latency, first notch 1.5 s after navigation: 0 px before, 100 px after; on production the first notch at 0.6 s / 1.0 s now scrolls (applied within ~0.5-1 s while the app boots) instead of being lost. No non-passive wheel/touch listeners. Synthetic touch scrolling did not work in headless Chrome on any page (harness limit), so touch is for the owner to confirm on a phone. Email: Gmail SMTP AUTH 235 from the VM; forgot → 202 with token row created, no delivery error logged; bad token 400; unknown email 202 (no enumeration). WebSocket 60 clients 45 s 12 reconnects PASS (max 160 ms). Cadence last 6 h: 8,645 gaps, one > 3 s (3.394 s, 17:08 UTC 26 Dec), none during two rolling deploys.
- Final audit (26 Dec, production, after deploying 5711b67): the 'Leaderboard/Summaries are reconnecting' + 'server is having a moment' screens were the local Vite dev server running with no backend (every /api 502); production in a fresh headless Chrome loaded /arena, /arena/predict, /arena/stats, /arena/fans with every API call 200 and no error text. Dev proxy now falls back to the hosted API. API contract 12/14 by script; the 2 fails were the script's own: Ask is public by design, and 6 sequential chats outlast the 10 s window because AI moderation takes seconds; a concurrent burst of 7 gave 5×201 + 2×429 (Retry-After 10). Predictions with 3 new users: 201×3, duplicate 409, over in progress 409, past over 409, bad bucket 422, no token 401; settled over of 5 runs → 10/3/0 points as expected; leaderboard updated. WebSocket 60 clients 60 s 12 reconnects through wss://: every client 22 balls, same last seq, p50 64 ms, p99 77 ms, max 86 ms, PASS. Offline: SW active, offline reload shows the saved scorecard with the not-live banner. Ask: injection ignored (answered a stored fact), off-topic declined in 28 s, grounded question 1.3 s. Commentary last 60 min: 419 AI / 1,021 template (29 %). Cadence last 60 min: 1,441 balls, mean 2.499 s, max 3.394 s (one outlier at 17:08 UTC; no slow-tick warnings since the deploy); DB 0 duplicate and 0 missing seq. Scroll (headless Chrome, iGPU): median frame 7 ms, idle max 14 ms; 5–10 frames over 50 ms per full story scroll remain (GPU rasterisation as story layers are revealed; not main-thread). Backend 471 passed; ruff, tsc clean; oxlint 0 errors (pre-existing warnings only). Test users (5) and their data removed.
- Phase 10 production (https://krikbuzz-9357.eastasia.cloudapp.azure.com, 26 Dec): cadence over 24 h 34,559 deliveries, median 2.500 s, max 2.53 s (gaps above 3 s only during same-time restarts of both APIs; fixed by rolling `update.sh`, max 2.501 s during a full update); DB integrity 75,607 balls, 0 duplicate seq, 0 seq gaps; 60 WS clients through `wss://` with 12–15 reconnects PASS twice (p99 28 / 22 ms); auth E2E 16/16 desktop + 16/16 mobile; API contract 15/15; 78-capture device sweep clean; CI backend/frontend/secrets green; VM ~1 GB of 3.9 GB RAM, load ~0.3; backups verified (cron was missing, fixed).
- Phase 10 auth/regression (local production build, headless Edge): `scripts/e2e-auth.mjs` 16/16 PASS on desktop and 16/16 on mobile (390×844, touch): invalid email blocked, short password message, signup → /arena, session survives refresh, profile shows the user, fan → simulate 403 and /admin gate, passkey added (virtual authenticator) and used to sign in without a password, logout clears the session (also after refresh), visitor /profile asks to log in, duplicate email (different case) and wrong password rejected with messages, corrupted/expired token signs out without a crash, forgot password answers honestly (SMTP not configured yet), no console errors. PWA: SW active + controlling, offline reload shows the saved scorecard banner, DevTools push shows the notification. Backend 462 passed + cadence test alone passed; ruff clean; tsc clean; oxlint 0 errors. WS 60 clients 40 s 10 reconnects p99 125 ms PASS. Not testable locally: the public HTTPS domain, real phones, real e-mail delivery, real speech recognition.
- Phase 10 storage: no Krikbuzz leftovers on C: temp; removed 108 KB tool caches and earlier ~20 MB of test reports/screenshots; npm/pip have no extraneous packages; shared npx caches on E: (vercel 186 MB, create-vite 1.3 MB) not attributable to this project and left for the owner to decide.
- Phase 9 (final redesign, production build, headless Edge): celebrations from natural live events over 100 s: full-screen at 13.5 / 51.0 / 81.9 / 98.7 s (min spacing 16.8 s), events inside the cooldown → chips (incl. a WICKET 1.7 s after a FOUR moment), nothing on load; /arena/fans 45 s and level Off 45 s: none; reduced motion: no transform animation or ball flight; a click at a button under the overlay reaches the button, page scrolls. Frame times (real GPU): worst frame after the first moment 28 ms; 4× CPU mobile 90 ms. Predictions: countdown matches the feed (7.1 ov → over 9 locks in 5 balls); POST 201. Chat: badge on a new WS message while scrolled up, jump → bottom and badge cleared. Ask: grounded answer, Copy, session history. Sweep 11 routes × 11 viewports (320–1920 + 844×390): 121 captures, no exceptions or console errors, no overflow (only the known clipped auth ball). 9 consecutive landing loads in one tab (crashed on the 7th before the pagehide fix). Backend: 462 passed + live-cadence test passed alone (it failed by 18 ms, 3.018 s, inside the full suite while browser QA shared the remote DB); ruff clean; tsc clean; oxlint 0 errors. WebSocket 60 clients 60 s 12 reconnects: p50 117 ms, p99 268 ms, PASS. Cadence of the last 60 balls: median 2.51 s, p90 2.73 s, one 17.7 s gap (a 7.5 s tick of which 1 s DB, plus lease loss, during a DNS failure on this laptop's network). Development test accounts (7) and their chats/predictions removed; real accounts untouched.
- Phase 9 (continued): long tasks during a scripted full-story scroll: 2 (306 + 361 ms) → 0; scroll blocking 0 ms desktop and mobile; CLS 0; stadium segments ~17.5 ms avg at 1440×900 on this GPU, broadcast segment 40 → 26–28 ms avg after removing the blur. Live checks: signup 201 / login 200 / wrong password 401 / no-token chat 401 / fan simulate 403; prediction 201, duplicate 409, current over 409; 7 concurrent chats → 5×201 + 2×429; threat → 422; Ask "Tendulkar 2003" refused; Ask score answered from data; seq strictly increasing; idle cadence max 2.75 s. WebSocket 60 clients, 12 reconnects: p50 82 ms, p99 162 ms, no gaps/duplicates, PASS. 463 tests passed; ruff/tsc clean; oxlint 0 errors; sweep 11 routes × 9 viewports, light+dark: no exceptions, no overflow. Secrets: none in tracked files or history (only a CI throwaway localhost password and `.env.example` placeholders).
- Phase 9 (production build, headless Edge on the real GPU, `.tmp` probe): landing CLS 1.95 → 0 (desktop) and 1.20 → 0 (mobile); main-thread blocking during the 10 s scripted scroll 1,277 → 116 ms (desktop) and 880 → 4 ms (mobile); blocking at load 2,701 → 922 ms (desktop), 274 → 204 ms (mobile); scroll frame p95 ≤ 14 ms, janky frames ≤ 0.6 %; arena CLS at load 0.50 → 0 (mobile), 0.10 → 0.05 (desktop); JS heap 16–19 MB. Headless rAF is not capped at 60 Hz, so FPS figures (110–144) only show headroom. Lighthouse not installed (not added to keep installs minimal); figures above are the lab equivalents.
- Phase 9 celebrations (natural live events): first FOUR → Minimal band 1,157 ms; FOUR 12.5 s later → compact chip only (3.5 s); WICKET 15 s after the first → band; reload → nothing replayed.
- Phase 9 regression: 463 backend tests passed; ruff clean; tsc clean; oxlint 0 errors; npm audit 0 vulnerabilities; Python deps only patch updates pending. Load: 1 instance 50 clients 45 s 10 reconnects p50 42 ms p99 80 ms PASS; 2 instances (Redis) 64 clients 40 s 10 reconnects p50 40 ms p99 44 ms PASS. Route sweep: 11 routes × 9 viewports (320–1920 + 844×390 landscape), light + dark at 390/1440: no runtime exceptions, no page-level horizontal overflow.
- Phase 8: 463 passed (9 push tests: RFC 8291 vector, round trip, VAPID JWT, SSRF allow-list, routes, prefs-aware fan-out, 410 pruning). Real FCM: our signed request → 410 (fake device, auth accepted); mis-signed → 403. Headless Edge on the production build: SW active and controlling, shell cached; offline reload shows "Saved HH:MM" scorecard + banner (no live claim); back online → LIVE with fresh score; DevTools-delivered push displays "WICKET! MON 101/4 (12.3 ov)" with icon and /arena link; Install button offered (beforeinstallprompt fired); voice: mic blocked → clear message, unsupported browser → mic hidden + message; push unsupported → message. Not verifiable headless: a real browser push subscription ("push service error" in headless) and real speech recognition.
- Phase 7: 454 passed (7 new account/passkey tests incl. a software authenticator: register, login, replay, wrong origin, forged signature). ruff clean; tsc clean; oxlint 0 errors; build OK (main JS 93 KB gzip; three.js 147 KB gzip, landing only). Screens checked at 320/375/390/430/768/1024/1440/1920 + 844×390 landscape, light and dark: no horizontal overflow; nav link probe: every visible link is the topmost element. Live SIX via admin simulate shows the in-scoreboard celebration.
- Phase 6: 447 passed (14 AI tests). Live, real keys, ~10 requests: commentary 71/90 grounded in 2.7 s, Ask via AI verified, moderation flagged a threat in 0.2 s, summary rewritten with numbers intact, real server stored AI lines on live balls.
- Phase 1: health contract, builds, lint.
- Phase 5: 433 passed (tests ran against real Redis Cloud for bus + limiter).
- Phase 4 part 2: Redis Cloud free (Singapore, no TLS; HMAC-signed bus). 2 instances, 64 clients, 60 s, 12 reconnects: 1,515 live deliveries, p50 44 ms, max 68 ms, PASS. Hard-kill leader failover: 6.6 s (lease 5 s, poll 1 s); during it fans saw no gaps (max 331 ms latency).
- Phase 4: 388 passed (12 WS: replay, live <=1 s, handoff race with 12 clients, lost message refill, watchdog, bad params; bus HMAC; hub ordering; idle pause). Load test 1 instance: 60 clients, 45 s, 10 reconnects, 925 live deliveries, p50 10 ms, max 29 ms, PASS.
- Phase 3: 375 passed (engine rules + 300-game invariants, seq persistence across restart and loops, concurrent bowlers, lease fencing/failover, cadence <= 3 s measured, REST contract, admin simulate, DB constraints). Live: ~2.5 s gaps, max 2.8 s from the laptop (Neon latency jitter; production runs next to the DB).
- Phase 2: `pytest` 38 passed (twice) against Neon: signup/login contract shapes, validation 422, case-insensitive email, 409 duplicate, 5 concurrent signups → exactly one 201, role injection ignored, bad/expired/forged/alg-none tokens 401, deleted user 401, fan 403 / admin 200, DB role overrides token, admin seed idempotent under concurrency, Argon2id persisted, 4 DB CHECK constraints. Live smoke test via Vite proxy OK. `ruff`: clean.

## Risks / blockers
0. First full-screen celebration on a cold GPU (fresh headless profile): one 0.3–1.7 s stalled frame (GPU work, no main-thread long task; input and score updates continue); later celebrations worst frame 28 ms. Lighthouse on this laptop is noisy and its mobile runs include a 10 s unattributable task (scripting ~0.4 s), so its mobile performance scores are not representative.
0b. Cadence: under heavy local load vs the remote DB a delivery gap reached 9.1 s (idle max 2.75 s). Production must co-locate API and Postgres.
1. Storage (measured 12-23): 11.8 MB after 50 h; balls + commentary ≈ 330 B per delivery ≈ 11 MB/day → ≈ 0.45–0.5 GB by 31 Jan 2027. Fits a 1 GB plan; add a retention job (keep the last N days of commentary) if the chosen host is smaller.
2. RESOLVED (Postgres now runs on the VM; Neon only for development). Was: Neon free = 100 CU-h/month; 24/7 simulator needs ~186. Production DB must be elsewhere (self-hosted Postgres on the always-on VM, or another always-on free Postgres). Decide before deploy.
3. RESOLVED: public repo https://github.com/aditya30690/krikbuzz-live (history scanned with gitleaks: no secrets).
4. Gemini free daily limit unpublished for this account; if both providers are exhausted, commentary falls back to labelled templates (by design).

5. RESOLVED 27 Dec: password-reset email configured (Gmail SMTP, app password in the server's root-only .env, never in Git). Passkeys in production need WEBAUTHN_RP_ID/ORIGINS for the real domain.

6. Real-device push delivery and voice recognition still to be tried on a phone after deployment (needs HTTPS).

7. AI in production runs on a 1.5B open-weights model on the VM (no paid API is reachable from the region at ₹0). It is slow and small: Ask answers outside the router take 30 to 45 s, and only about 25 to 45% of commentary lines pass the outcome checks (the rest are labelled templates). Summaries and moderation verified working with it on 26 Dec.
8. RESOLVED 27 Dec (see 5). Inbox receipt and clicking the link are to be confirmed by the owner (the SMTP mailbox is not readable from here).

## Next step
Owner checks on a phone: reset email received and link works, push on Android Chrome, voice Ask, install/offline, touch scroll; then submission (awaiting approval).
