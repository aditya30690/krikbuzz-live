# Krikbuzz Live

AI-powered real-time cricket match centre: an always-live simulated match, ball-by-ball WebSocket feed with gap-free replay, over predictions with a live leaderboard, moderated fan chat, grounded AI commentary and Q&A, all wrapped in a cinematic scroll-driven 3D landing.

> Status: **Phase 5 (predictions, leaderboard, chat)** complete. See the feature table below; nothing is marked done until it is tested.

## Stack
| Layer | Tech |
|---|---|
| Frontend | React 19, Vite 8, TypeScript (3D: three / React Three Fiber, GSAP, added in Phase 7) |
| Backend | Python 3.13, FastAPI, Uvicorn |
| Data | PostgreSQL (managed), Redis Pub/Sub (managed) |
| Edge | Caddy: HTTPS, static UI, round-robin across 2 API instances |

## Local setup (Windows / macOS / Linux)
```bash
# Backend
cd backend
python -m venv .venv
.venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
cp ../.env.example .env       # set DATABASE_URL (direct, non-pooled Postgres URL)
alembic upgrade head          # create/upgrade tables in the `krikbuzz` schema
uvicorn app.main:app --reload --port 8000

# Frontend (second terminal)
cd frontend
npm install
npm run dev                   # http://localhost:5173, proxies /api and /ws to :8000 if it answers,
                              # else to the hosted API (set VITE_DEV_API to choose)
```

Load test: `python scripts/loadtest.py --url ws://127.0.0.1:8001/ws [--url ws://127.0.0.1:8002/ws] --clients 60 --seconds 60 --churn 10`

Tests: `cd backend && pytest -q` (DB tests use a throwaway schema; skipped if no DATABASE_URL) · Lint: `ruff check .` and `cd frontend && npm run lint`.
Browser auth E2E (signup, validation, refresh, logout, duplicate/wrong password, expired token, roles, passkeys via a virtual authenticator, forgot password): `cd frontend && node scripts/e2e-auth.mjs <baseUrl> [--mobile]` (passkeys need the configured origin, e.g. http://localhost:5173 or the HTTPS domain).

## Environment
All configuration is via environment variables; see [.env.example](.env.example). No secrets are committed. In production the API refuses to start without a strong `JWT_SECRET`.

## API conventions
- `POST /api/auth/signup` → **201**, `POST /api/auth/login` → **200**; both `{"token","user":{id,email,name,role,createdAt,favoriteTeam,avatar,prefs}}`. `name` is optional (defaults to the email prefix); passwords 8–128 chars. `GET /api/auth/me` → `{"user":{...}}`.
- Auth errors: 401 (missing/invalid/expired token, wrong credentials), 403 (not admin), 409 (email taken), 422 (validation; FastAPI's list-form `detail`).
- JSON keys are camelCase.
- `GET /api/matches` → `{"matches":[{id,title,lastSeq,game,innings,status,score,target,requiredRate,striker,nonStriker,bowler,...}]}`; `GET /api/matches/:id` → `{"match":{...}}`.
- `GET /api/matches/:id/balls?since=N&limit=L` → `{"balls":[...],"lastSeq":N,"hasMore":bool}`: balls with `seq > since`, ascending, at most 1000 per page (`hasMore` → ask again from the last seq). Without `since`: the most recent `limit` balls.
- Ball object (REST and WebSocket): `{"type":"ball","seq","matchId","game","innings","over","ball","label":"12.3","legal","battingTeam","batter","nonStriker","bowler","runs","runsBat","extras":{type,runs}|null,"boundary","wicket":{kind,playerOut}|null,"freeHit","event":"FOUR"|"SIX"|"WICKET"|null,"marker":"over_end"|"innings_end"|"match_end"|null,"score":{runs,wickets,overs,legalBalls,runRate},"ts"}`.
- WebSocket `/ws?matchId=demo&since=N`: first `{"type":"hello","lastSeq"}`, then every ball with `seq > N` in order (replay), then `{"type":"live"}`, then live balls. Without `since`: live from now. Close codes: 4400 bad query, 4404 unknown match, 1013 too slow (reconnect with `since`).
- `POST /api/matches/:id/predictions` `{innings, over, bucket}` (auth) → **201** `{"prediction":{id,matchId,game,innings,over,bucket,status:"pending",points:null,overRuns,createdAt}}`. `over` is zero-based. 409 if the over has begun (its first delivery, legal or not) or already predicted; 422 invalid. Points when the over ends: exact bucket 10, adjacent 3, else 0 (runs = all runs in the over incl. extras). Overs never bowled (innings ended) become `void`. After a game ends, predictions target the next game. `GET .../predictions` → the caller's own.
- `GET /api/matches/:id/leaderboard` → `{"leaderboard":[{rank,userId,name,points,settled,exact}],"players":N}` (ties share a rank). Also pushed live over WebSocket as `{"type":"leaderboard",...}` after every over.
- `POST /api/matches/:id/chat` `{text}` (auth) → **201** `{"message":{type:"chat",id,matchId,user:{id,name},text,createdAt}}`; 429 with `Retry-After` past 5 messages/10 s (blocked attempts count); **422** if moderation blocks it. `GET .../chat?before=&limit=` → `{"messages":[...]}` oldest first. New messages are pushed over WebSocket.
- Login is throttled to 10 attempts per account per 5 minutes (429).
- Accounts: `PATCH /api/auth/me` `{name?,favoriteTeam?:"MON"|"THR"|"",avatar?:dataURL|"",prefs?}`; `POST /api/auth/password` `{currentPassword,newPassword}` → new `{token,user}`, other sessions revoked; `GET /api/auth/me/stats` (accuracy, points, rank, history, achievements).
- Password reset: `POST /api/auth/forgot` `{email}` → 202 with the same message whether or not the account exists (rate-limited; **503 if email is not configured**); `POST /api/auth/reset` `{token,password}` → `{token,user}`. Links are single-use, expire in 30 min, stored only as SHA-256 hashes.
- Passkeys (WebAuthn, verified server-side): `POST /api/auth/passkeys/register/options|verify` (auth), `GET /api/auth/passkeys`, `DELETE /api/auth/passkeys/:id`, `POST /api/auth/passkeys/login/options|verify` → `{token,user}`.
- Every ball carries `"commentary":{"text","source":"ai"|"template"}` (REST, replay and live). `source:"template"` marks the deterministic fallback line, so AI and non-AI text are always distinguishable.
- `POST /api/matches/:id/ask` `{question}` (1–300 chars, no auth) → **200** `{"answer":"..."}`; 429 past 10 questions/minute per client. Answers come only from this match's stored balls; unsupported questions get an explicit refusal.
- `GET /api/matches/:id/summaries` → `{"summaries":[{type:"summary",game,innings,headline,highlights:[3 strings],source,createdAt}]}`, newest first; also pushed over WebSocket as `{"type":"summary",...}` when an innings ends.
- `POST /api/matches/:id/simulate` (admin): optional body `{"event":"dot|single|two|three|four|six|wicket|wide|noball|bye|legbye","count":1-30}` bowls deliveries immediately → `{"balls":[...]}`.
- JSON everywhere. Errors: `{"detail": "<message>"}` with the proper HTTP status (401, 403, 404, 409, 422, 429).
- Collections are wrapped in an object named after the resource: `{"matches":[...]}`, `{"balls":[...]}`, `{"leaderboard":[...]}`.
- **`over` is zero-based**, matching cricket notation: ball `12.3` is `over: 12`, `ball: 3`. The first over of an innings is `over: 0`. Predictions use the same index.
- `seq` is a per-match integer that only ever increases (across match loops and server restarts). `since=N` returns balls with `seq > N`.

Full contract and formats: [ARCHITECTURE.md](ARCHITECTURE.md).

## Feature status
| ID | Feature | Status |
|---|---|---|
| — | `GET /api/health` → `{"status":"ok"}` | Done, contract-tested |
| M1 | Signup/login, Argon2id, JWT, fan/admin roles | Done, 38 tests (contract, security, concurrency, constraints) |
| M2 | Always-live `demo` match, a ball every 2.5 s, looping forever | Done: 315 engine tests + 23 simulator/API tests |
| M3 | WebSocket fan-out, ordered replay, reconnect recovery | Done: 12 WS tests; load test 60 clients, 925 live deliveries, max 29 ms, 0 gaps/dups across 10 reconnects (single instance) |
| M4 | Predictions (locked before the over starts, one per fan per over, 10/3/0) and live leaderboard | Done: 30 tests incl. concurrent duplicates and predictions racing the first ball |
| M5 | Persistent live chat, 5 msgs/10 s (Redis, cross-instance), moderation 422 | Done: deterministic filter (profanity, slurs, threats, insults aimed at a person; English + Hinglish) + AI layer (first available model in the chain; fails open to layer 1 if AI is down) |
| M6 | AI commentary, Ask the Match | Done: a line for every ball stored in the ball's own transaction (look-ahead batches, zero feed delay, labelled template fallback); Ask answers from verified facts with citation checks, else refuses |
| M7 | Responsive, accessible UI | Done: mobile-first (checked 320–1920 px and landscape), loading/empty/error states, keyboard focus, reduced motion, light/dark/system themes; cinematic 3D landing (ball → stands → aerial → broadcast delivery that takes the stumps) with Skip/Replay intro, adaptive resolution and a static fallback; broadcast-style FOUR/SIX/WICKET celebrations Full (full-screen, default) / Minimal (in the scoreboard) / Off, at most one full moment every 15 s and never for replayed balls |
| G1 | Redis scaling across 2 instances | Done: 64 clients split over 2 instances via Redis Cloud, 1,515 live deliveries, max 68 ms, 0 gaps/dups across 12 reconnects; leader crash failover measured 6.6 s |
| G2 | AI innings summary | Done: 3 highlights chosen from the scorecard, AI-phrased, each rewrite checked to keep exactly its numbers and players |
| B1 | Wicket push notifications | Done: Web Push (VAPID + RFC 8291 encryption, no extra dependency), opt-in per device, wicket/boundary/result preferences, sent once by the bowling instance; 9 tests incl. the RFC test vector |
| B2 | Installable PWA, offline scorecard | Done: manifest + icons, service worker precaches the app shell; offline the last saved scorecard is shown labelled "Saved HH:MM" (never as live) and recovers automatically |
| — | Scorecard download and match sharing (Stats page) | Done: plain-text scorecard built in the browser from the stored balls; Web Share sheet or copied link |
| B3 | Voice Ask the Match | Done: browser speech recognition (Chrome, Edge, Safari) with optional spoken answers; hidden with a message where unsupported |

## Password-reset email
Production sends reset links through Gmail SMTP (port 587, STARTTLS, app password; free). Verified 27 Dec: SMTP login accepted from the VM (235), reset request created a token and the send raised no error. Links are single use, expire in 30 minutes, retire older links and sign out every session. Without SMTP settings the reset form says email is not configured (no fake success). To enable it, set in `.env`:
- Gmail: `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_USER=<your Gmail>`, `SMTP_PASSWORD=<16-character App Password>` (Google Account → Security → 2-Step Verification → App passwords), `MAIL_FROM=<your Gmail>`.
- or Brevo (free): `SMTP_HOST=smtp-relay.brevo.com`, `SMTP_PORT=587`, SMTP login/key from Brevo.
- `PUBLIC_URL` = the site's address (used in the link). For passkeys in production also set `WEBAUTHN_RP_ID` (bare domain) and `WEBAUTHN_ORIGINS`.

## Push notifications, offline and voice
- **Alerts:** Profile → Notifications → *Turn on wicket alerts* (needs a signed-in fan and the production build/installed app, because alerts are delivered to the service worker). iPhone/iPad: add to Home Screen first (iOS 16.4+). Preferences choose wickets (default on), boundaries, results.
- **Server keys:** set `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` (see `.env.example`). Subscriptions are only accepted for the browsers' push services (FCM, Mozilla, Windows, Apple), so the server can't be made to call other URLs.
- **Install / offline:** the browser's *Install app* (or the header's install button). `/api` and `/ws` are never cached; offline you see the scorecard this device last saved, marked with its time; chat, predictions and Ask are disabled until you reconnect.
- **Voice:** the mic in Ask the Match uses the browser's speech service (Chrome/Edge send audio to their provider; Krikbuzz never receives audio). Firefox has no speech recognition, so typing is shown instead.
- Local check of the production build: `npm run build && npx vite preview` (proxies `/api` and `/ws` like dev).

## Test logins
Sign up on the live site to get a fan account (email + password, or add a passkey afterwards). The admin account (needed only for `POST /simulate` and `/admin`) is created from server config (`ADMIN_EMAIL`/`ADMIN_PASSWORD`) and its credentials are shared with evaluators through the submission form, never in this repository. Signup always creates fans.

## Live site
**https://krikbuzz-9357.eastasia.cloudapp.azure.com** (runs 24/7, independent of any laptop).

- Hosting: one Azure VM (Standard_B2als_v2, 2 vCPU / 4 GB, Ubuntu 24.04, East Asia) running `deploy/docker-compose.yml`: Caddy (automatic HTTPS, round-robin across 2 API instances), 2 FastAPI instances (G1), Postgres 18 and Redis 7 on the same host. Every container restarts automatically (`restart: unless-stopped`); nightly database backups (7 days).
- Set up with `deploy/setup.sh` (secrets generated on the server, `.env` mode 600) and `deploy/migrate-neon.sh` (one-time copy of the development data).
- AI on the live site: Groq and Gemini refuse requests from the server's region (Hong Kong), and the app never routes around a provider's regional restrictions. The student subscription has no Azure OpenAI quota, and Mistral's API now needs a pay-as-you-go plan, so production runs an open-weights model on the same VM at no cost: **Qwen2.5-1.5B-Instruct (Q4_K_M) on llama.cpp** (`COMPOSE_PROFILES=llm`, `LOCAL_LLM_URL`, `LOCAL_LLM_MODEL`), CPU-capped at 1.5 cores with low priority so the simulator and API always come first. Measured on the live site (26 Dec): AI moderation answers in about 4 s and blocked insults the word lists missed; Ask answers outside the instant router take 30 to 45 s and are checked against the cited facts before they are shown; innings summaries are rewritten one highlight per call, and each must keep its source numbers and names; about 25 to 45% of commentary lines are AI, and every other line is a labelled template. Fans' Ask and moderation requests pre-empt background commentary on the model. AI badges appear only on content the model wrote and the checks accepted. Mistral, Azure OpenAI, Groq and Gemini remain supported providers (`MISTRAL_API_KEY`, `AZURE_OPENAI_*`, `GROQ_API_KEY`, `GEMINI_API_KEY`).
- Deploys use `sudo sh deploy/update.sh` (rolling restart, one API instance at a time): measured max delivery gap during a full update 2.501 s. Nightly `pg_dump` backups at 03:15 UTC, kept 7 days.
- Verified on the live site (26 Dec 2026): API contract 15/15 (health, signup/login shapes, matches, ordered `balls?since`, prediction + invalid bucket 422, leaderboard, chat, abusive chat 422, 5 msgs/10 s → 429, Ask, simulate 403 fan / 401 anonymous, bad token 401); 78 screenshots (13 routes × Android 360, iPhone 390, iPad portrait/landscape, 1366 laptop, 1920 desktop) with no layout breakage or console errors; 34,559 deliveries in 24 h with median gap 2.500 s, max 2.53 s, none over 3 s; WebSocket load test through the public `wss://` URL with 60 clients and 12 reconnects, every ball once and in order, p99 latency 28 ms; browser auth test 16/16 on desktop and 16/16 on mobile (signup, sessions, roles, passkeys).

## AI usage
See [AI_USAGE.md](AI_USAGE.md).

## Project description
Krikbuzz Live is an always-on, AI-powered cricket match centre: a simulated T20 bowls a ball every 2.5 s, streamed to every fan over WebSockets with gap-free replay on reconnect.
Fans predict the next over on a live leaderboard, chat with AI moderation, and ask questions answered only from recorded ball data, with grounded AI commentary and innings summaries.
Built with FastAPI, Postgres, Redis pub/sub across instances, React and three.js, plus wicket push alerts, an installable offline PWA and voice questions.
