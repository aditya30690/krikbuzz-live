<p align="center">
  <img src="docs/assets/landing-hero.jpg" alt="Krikbuzz Live landing page: Every ball. Every run. Live." width="100%">
</p>

<h1 align="center">Krikbuzz Live</h1>

<p align="center"><b>A real-time cricket match centre: every ball live in under a second, grounded AI commentary, over predictions, moderated fan chat and answers taken only from the ball-by-ball record.</b></p>

<p align="center">
  <a href="https://krikbuzz-9357.eastasia.cloudapp.azure.com"><b>Live demo: krikbuzz-9357.eastasia.cloudapp.azure.com</b></a>
</p>

<p align="center">
  <a href="https://github.com/aditya30690/krikbuzz-live/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/aditya30690/krikbuzz-live/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="React" src="https://img.shields.io/badge/React-19-20232a?logo=react&logoColor=61dafb">
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-7-3178c6?logo=typescript&logoColor=white">
  <img alt="Vite" src="https://img.shields.io/badge/Vite-8-646cff?logo=vite&logoColor=white">
  <img alt="three.js" src="https://img.shields.io/badge/three.js-r188-000000?logo=threedotjs&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.168-009688?logo=fastapi&logoColor=white">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.13-3776ab?logo=python&logoColor=white">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-18-4169e1?logo=postgresql&logoColor=white">
  <img alt="Redis" src="https://img.shields.io/badge/Redis-7-dc382d?logo=redis&logoColor=white">
  <img alt="Azure" src="https://img.shields.io/badge/Hosted_on-Azure_VM-0078d4?logo=microsoftazure&logoColor=white">
</p>

<p align="center">
  <a href="#overview">Overview</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#requirement-status">Requirements</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#walkthrough-questions">Walkthrough</a> ·
  <a href="#local-setup">Setup</a> ·
  <a href="#api-contract">API</a> ·
  <a href="#security-and-ai-guardrails">Guardrails</a> ·
  <a href="#testing-and-measured-results">Testing</a> ·
  <a href="#deployment">Deployment</a> ·
  <a href="#known-limitations">Limitations</a>
</p>

---

## Overview

**Problem statement (AccioJob India AI Open Round 2, Full Stack, Build track).** Build a real-time cricket match centre in which fans follow a live match ball by ball. It needs authentication with roles, an always-live match, WebSocket delivery to many fans with reconnect recovery, over predictions with a leaderboard, rate-limited and moderated chat, AI commentary and Q&A grounded in the match data, and a responsive, accessible UI. Optional goals are horizontal scaling and AI innings summaries, and the bonuses are push alerts, offline support and voice questions.

**What Krikbuzz Live does.**
- **The match.** A simulated T20, *Monsoon Mavericks vs Thar Falcons*, bowls a delivery every 2.5 s, around the clock. Each game loops into the next with no breaks.
- **The record.** Every delivery is stored with a strictly increasing sequence number. The scoreboard, charts, predictions, chat, AI commentary, Ask the Match, innings summaries and push alerts are all derived from that one record.
- **Honest AI labels.** Nothing on the page claims more than the data supports. AI text is labelled AI only when the model wrote it and the checks accepted it. Offline data is labelled with the time it was saved.

**Key features**
- **Live Arena.** Broadcast-style scoreboard, ball-by-ball feed with commentary, momentum, top performers, wickets and boundaries.
- **Celebrations.** Full-screen FOUR, SIX and WICKET moments. They come only from genuinely live balls, at most one every 15 s, and can be set to Full, Minimal or Off.
- **Prediction Arena.** Call the runs in an upcoming over (0-5, 6-10, 11+). Picks lock at the over's first ball and score 10 / 3 / 0, with a live leaderboard.
- **Fan Zone.** Persistent real-time chat, limited to 5 messages per 10 s and checked by a word filter plus AI moderation.
- **Ask the Match.** Questions are answered only from this match's stored balls; anything the data cannot support gets a refusal. Voice input is available where the browser supports speech recognition.
- **Analytics.** Worm and Manhattan charts, partnerships, a downloadable scorecard and match sharing.
- **Accounts.** Email and password (Argon2id), passkeys (WebAuthn), password reset by email, profile with favourite team, avatar and prediction stats.
- **Wicket push alerts, installable PWA, offline scorecard.**
- **Cinematic landing.** A scroll-driven 3D cricket ball, stadium and broadcast delivery (three.js) with a static fallback and a Skip intro control.

## Screenshots

All images are real screenshots of the live site, taken in headless Chrome on 27 Dec 2026. The chat and leaderboard entries come from three demo accounts (`@example.com`) created for the captures and removed afterwards.

<table>
  <tr>
    <td width="50%"><img src="docs/assets/landing-story.jpg" alt="Scroll story on the landing page"><br><sub><b>Landing scroll story.</b> 3D ball, stadium and broadcast delivery, with a static shell painted before any JavaScript.</sub></td>
    <td width="50%"><img src="docs/assets/arena-dark.jpg" alt="Live Arena scoreboard, dark theme"><br><sub><b>Live Arena (dark).</b> Score, batters, bowler, this over, momentum, top performers, wickets and boundaries.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/arena-light.jpg" alt="Live Arena, light theme"><br><sub><b>Live Arena (light).</b> Light, dark and system themes.</sub></td>
    <td><img src="docs/assets/commentary.jpg" alt="Ball-by-ball commentary feed"><br><sub><b>Ball-by-ball feed.</b> Each line is labelled AI or TEMPLATE.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/predict.jpg" alt="Prediction Arena and leaderboard"><br><sub><b>Prediction Arena.</b> Lock countdown, scored history and the live leaderboard.</sub></td>
    <td><img src="docs/assets/fans.jpg" alt="Fan Zone chat"><br><sub><b>Fan Zone.</b> Real-time chat, AI moderated, 5 messages per 10 s.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/ask.jpg" alt="Ask the Match"><br><sub><b>Ask the Match.</b> Answers come only from the recorded deliveries; voice input where supported.</sub></td>
    <td><img src="docs/assets/stats.jpg" alt="Match analytics"><br><sub><b>Analytics.</b> Worm, Manhattan, scorecard download and sharing.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/login.jpg" alt="Login page"><br><sub><b>Authentication.</b> Email and password, passkeys, password reset.</sub></td>
    <td><img src="docs/assets/profile.jpg" alt="Profile page"><br><sub><b>Profile.</b> Favourite team, avatar, prediction stats, alerts, passkeys.</sub></td>
  </tr>
  <tr>
    <td colspan="2"><img src="docs/assets/offline.jpg" alt="Offline scorecard"><br><sub><b>Offline PWA.</b> With no connection, the last saved scorecard is shown with its save time and is never presented as live.</sub></td>
  </tr>
</table>

<p align="center">
  <img src="docs/assets/mobile-arena-dark.jpg" alt="Mobile Live Arena, dark" width="30%">
  <img src="docs/assets/mobile-arena-light.jpg" alt="Mobile Live Arena, light" width="30%">
  <img src="docs/assets/mobile-fans.jpg" alt="Mobile Fan Zone" width="30%">
  <br><sub><b>Mobile (390 × 844).</b> Bottom navigation, dark and light themes, Fan Zone.</sub>
</p>

## Requirement status

Status means verified on the live site unless it says otherwise. Figures are measured, not estimated; see [Testing and measured results](#testing-and-measured-results).

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| M1 | Authentication, server-enforced roles | **Done** | Argon2id, JWT with a token version (password change or reset signs out every session), role read from the database on every request; signup cannot set a role; fan on `/simulate` gets 403, anonymous gets 401. 81/81 hostile API checks on production. |
| M2 | Always-live match, correct scoring, persistent deliveries, increasing `seq` | **Done** | A delivery every 2.5 s on a fixed-rate schedule (config rejects intervals over 3 s). Last 12 h: 17,284 gaps, mean 2.499 s, max 2.545 s, none over 3 s. 109,377 balls stored with 0 duplicate and 0 missing `seq`. 315 engine tests. |
| M3 | 50+ concurrent clients, delivery within 1 s, ordered reconnect replay | **Done** | 60 clients split across both instances, 12 forced reconnects: every client got every ball once, in order; latency p50 22 ms, p99 70 ms, max 71 ms (measured on the VM). Also passes through the public `wss://` URL. |
| M4 | Prediction locking, scoring, live leaderboard | **Done** | Locked at the over's first ball (409), one pick per over (409), bad bucket 422, settlement 10 / 3 / 0 in the ball's own transaction, leaderboard pushed after every over. |
| M5 | Real-time chat, rate limiting, AI moderation | **Done** | Concurrent burst of 7 gives 5 × 201 and 2 × 429 (`Retry-After: 10`); abuse gives 422. Production moderation set: 0 of 10 benign messages blocked, 4 of 4 abusive blocked (twice). |
| M6 | AI commentary and Ask the Match, grounded | **Partial** | Every ball carries a labelled line (`ai` or `template`), and AI lines pass grounding checks before they are shown. Coverage is low: 30% AI before 27 Dec (2,618 of 8,640 in 6 h). Since then the model writes only for key deliveries (FOUR, SIX, WICKET), because the VM's CPU budget ran out (see [limitations](#known-limitations)). Ask answers from stored data in about 0.2 s for routed questions and refuses unsupported ones; see [Testing](#testing-and-measured-results). |
| M7 | Responsive, accessible UI | **Done** | 12 routes × phone / tablet / desktop × light / dark: 0 exceptions, 0 console errors, 0 horizontal overflow. Keyboard focus, labelled controls, live regions, reduced motion, loading, empty, error and offline states. |
| G1 | Two backend instances over Redis pub/sub | **Done** | `api1` and `api2` behind Caddy; each ball is published once on an HMAC-signed Redis bus and fanned out by both; lease failover measured at 6.6 s; rolling deploy max gap 2.501 s. |
| G2 | AI innings summaries with three highlights | **Done** | Three highlights chosen from the scorecard, AI-rephrased one per call; each rewrite must keep its exact numbers and names, otherwise the original sentence is kept and labelled. |
| B1 | Wicket push notifications | **Partial** | Web Push with VAPID and RFC 8291 encryption, opt-in per device, sent once per wicket by the instance that bowled; 9 tests including the RFC test vector; a real FCM endpoint accepted the signed request. Delivery to a real phone has not been tested yet. |
| B2 | Installable PWA, offline scorecard | **Done (desktop, headless)** | Service worker active and controlling, offline reload shows the saved scorecard labelled with its time, recovers automatically on reconnect. Install on a real phone not yet tested. |
| B3 | Voice Ask | **Partial** | Web Speech recognition with denied-permission and unsupported-browser messages (verified headless). Real speech recognition not yet tested on a device. |

## Architecture

```mermaid
flowchart LR
    Fan["Browser / PWA"] -- "HTTPS + WSS" --> Caddy["Caddy<br/>TLS, static UI,<br/>load balancer"]
    Caddy --> A1["api1 FastAPI<br/>simulator leader"]
    Caddy --> A2["api2 FastAPI"]
    A1 --> PG[("PostgreSQL<br/>source of truth")]
    A2 --> PG
    A1 <--> RD[("Redis<br/>pub/sub, rate limits")]
    A2 <--> RD
    A1 --> LLM["llama.cpp<br/>Qwen2.5-1.5B"]
    A2 --> LLM
```

PostgreSQL is the source of truth: a ball, its commentary and any prediction settlement commit in one transaction under a row lock that also allocates `seq`. Redis only carries notifications, so a lost message never loses data: hubs refill gaps from PostgreSQL by `seq`. [ARCHITECTURE.md](ARCHITECTURE.md) has the full diagrams and decisions:
- system overview, delivery pipeline and reconnect replay;
- AI commentary and Q&A pipeline;
- authentication and roles, prediction state machine;
- data model (ER diagram) and Azure deployment;
- design decisions and trade-offs.

## Walkthrough questions

**1. How does a reconnecting fan receive every missed ball, in order?**
- **Numbering.** Every delivery gets a per-match `seq` under a row lock on `match_state`, in the same transaction that stores the ball. `UNIQUE(match_id, seq)` backs it up, so numbers only increase, with no duplicates, across game loops, restarts and instances.
- **Reconnect.** The browser remembers the last `seq` it rendered and reconnects to `/ws?matchId=demo&since=<seq>`, with randomised back-off.
- **Replay.** The server subscribes to live balls first, then replays every ball with `seq > since` from PostgreSQL in order. It then drains the buffered live balls, skipping any `seq` it already sent, so a ball bowled during the replay is neither lost nor duplicated.
- **Safety nets.** The client drops duplicates and fetches `GET /balls?since=` if it ever sees a gap. A client too slow to keep up is disconnected (1013) and simply replays.
- **Measured.** 60 clients with 12 forced reconnects: every client got every ball exactly once, in order.

**2. How is the AI prevented from inventing statistics?**
- **Commentary.** The model is given one delivery in plain words, taken from the stored ball. Its sentence must pass three checks:
  - every number (digits or words such as "fifty") must appear in that ball's data;
  - only the batter, non-striker and bowler may be named;
  - the outcome must be true (no boundary or wicket that didn't happen, no bowler credited with a shot).

  Lines that fail are replaced by deterministic lines labelled `template`.
- **Ask the Match.**
  - **Router.** Common questions are answered by a deterministic router computed from stored balls:
    - score, wickets, required rate and target, last over, who is on strike;
    - any named player's batting and bowling, and comparisons of up to three players;
    - powerplay, middle and death overs, fall of wickets, economy, most sixes and fours, milestones;
    - balls left, projected total, game number and the previous result.

    On production, 10 of 10 player-figure checks matched values computed independently from the public balls API, each answered in about 0.1 s.
  - **Facts.** Anything else gives the model a numbered list of facts computed from the stored balls. The answer must cite the facts it used, and every number and name in it must appear in those facts, or the reply becomes a refusal.
  - **Unsupported and injected questions.** Off-topic, future and real-world questions are refused, and instructions in the question are treated as text.
- **Innings summaries.** The model only rephrases highlights chosen by code, and each rewrite must keep its exact numbers and names.

**3. What breaks first at 100,000 concurrent fans, and how would it scale?** In order:
1. **WebSocket fan-out on one instance.** One Python event loop handles roughly 5 to 10k sockets before send latency nears the 1 s budget. Fix: add instances behind a load balancer. They are stateless apart from their hub, every instance already receives each ball once from Redis, and each ball is serialised once per instance rather than per socket.
2. **Reconnect storms after a deploy or network blip, all replaying from PostgreSQL.** Fix: serve recent balls from an in-memory or Redis ring buffer, plus a read replica; client back-off is already jittered.
3. **PostgreSQL connections from many instances.** Fix: a pooler for read paths, with the simulator leader keeping its direct session.
4. **Write bursts at over boundaries (predictions, chat).** These are already rate-limited per fan; batch the leaderboard recomputation.

AI cost does not grow with the audience: commentary is planned per ball, not per fan, and Ask answers are cached per data version. A realistic target is 15 to 25 API instances, a managed Redis in the same region, PostgreSQL with a replica, and a CDN for the static app.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript 7, Vite 8, three.js r188 (landing only, code-split), service worker, Web Push, Web Speech API |
| Backend | Python 3.13, FastAPI 0.168, Uvicorn, SQLAlchemy 2.1 (async) with asyncpg, Alembic migrations, Pydantic settings |
| Data | PostgreSQL 18 (schema `krikbuzz`), Redis 7 (pub/sub bus, Lua sliding-window rate limiter) |
| AI | llama.cpp server with Qwen2.5-1.5B-Instruct (Q4_K_M) on the VM's CPU. Optional hosted providers (Mistral, Azure OpenAI, Groq, Gemini) are supported but not used in production: they are unavailable in the VM's region or not free. |
| Edge and hosting | Caddy 2 (automatic HTTPS, static files, round-robin), Docker Compose on one Azure VM |
| Quality | pytest, ruff, oxlint, tsc, GitHub Actions (backend, frontend, gitleaks secret scan) |

## Repository structure

```
backend/
  app/
    ai/          commentary planner, Ask router + fact checker, summaries, LLM provider chain
    cricket/     deterministic T20 engine (rules, rosters, seeded RNG)
    realtime/    simulator with lease leadership, WebSocket hub, Redis bus
    routes/      auth, account, matches, predictions, chat, ai, push, admin
    services/    moderation, rate limiting, e-mail, Web Push, alerts
  alembic/       migrations 0001-0006
  scripts/       loadtest.py (WebSocket load + reconnect churn)
  tests/         pytest suite (real PostgreSQL + Redis, no real AI calls)
frontend/
  src/pages/     Landing, Arena (Live, Stats, Predict, Fans, Ask), Account (auth, profile)
  src/components/ scoreboard, feed, charts, chat, Ask, brand
  src/lib/       API client, live feed (replay, dedupe, refill), theme, prefs, input-aware scheduling
  src/three/     cinematic landing scene
  scripts/       e2e-auth.mjs (browser auth end-to-end)
deploy/          docker-compose.yml, Caddyfile, setup.sh, update.sh (rolling), backup.sh
docs/assets/     README screenshots
```

## Local setup

Requirements: Python 3.13, Node 22+, a PostgreSQL database, and optionally Redis (without it, the bus and rate limiter run in-process).

```bash
# Backend
cd backend
python -m venv .venv
.venv/Scripts/activate              # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
cp ../.env.example .env             # set DATABASE_URL (direct, non-pooled) and JWT_SECRET
alembic upgrade head                # creates the krikbuzz schema
uvicorn app.main:app --reload --port 8000

# Frontend (second terminal)
cd frontend
npm install
npm run dev                         # http://localhost:5173; proxies /api and /ws to :8000 if it
                                    # answers, otherwise to the hosted API (VITE_DEV_API overrides)
```

Optional local model: `docker compose --profile llm up llm`, then set `LOCAL_LLM_URL` and `LOCAL_LLM_MODEL`.

### Environment variables

Everything is configured through environment variables; [.env.example](.env.example) lists them all with placeholders only. In production the API refuses to start without a strong `JWT_SECRET`.

| Group | Variables |
|---|---|
| Core | `APP_ENV`, `INSTANCE_ID`, `DATABASE_URL`, `DATABASE_SCHEMA`, `REDIS_URL`, `JWT_SECRET`, `JWT_TTL_MINUTES`, `CORS_ORIGINS` |
| Admin seed | `ADMIN_EMAIL`, `ADMIN_PASSWORD` (the only way to create an admin) |
| AI | `LOCAL_LLM_URL`, `LOCAL_LLM_MODEL`, optional `MISTRAL_API_KEY`, `AZURE_OPENAI_*`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `COMMENTARY_BATCH`, `COMMENTARY_LOW_WATER`, `COMMENTARY_LEAD` |
| E-mail | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_SSL`, `MAIL_FROM`, `PUBLIC_URL` |
| Passkeys | `WEBAUTHN_RP_ID`, `WEBAUTHN_RP_NAME`, `WEBAUTHN_ORIGINS` |
| Push | `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` |

### Test logins

- **Fan:** sign up on the live site with any email address and a password of 8 or more characters. You can add a passkey afterwards from the profile page.
- **Admin:** needed only for `POST /simulate` and `/admin`. It is created from server configuration, and its credentials are given to evaluators in the submission form, never in this repository. Signup always creates fans.

## API contract

These endpoint names and shapes are the required contract and are preserved exactly. JSON keys are camelCase, errors are `{"detail": "..."}` with the proper status, and authenticated routes use `Authorization: Bearer <token>`.

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/api/health` | — | `{"status":"ok"}` |
| POST | `/api/auth/signup` | `{email,password,name}` | **201** `{"token","user":{id,email,name,role,...}}`; 409 duplicate, 422 invalid |
| POST | `/api/auth/login` | `{email,password}` | **200** `{"token","user"}`; 401 wrong credentials, 429 after 10 tries / 5 min |
| GET | `/api/matches` | — | `{"matches":[{id,title,lastSeq,game,innings,status,score,target,...}]}` |
| GET | `/api/matches/:id/balls?since=seq` | — | `{"balls":[...],"lastSeq","hasMore"}`, `seq > since`, ascending, up to 1000 per page |
| WS | `/ws?matchId=id&since=seq` | — | `hello`, replayed balls, `live`, then live `{"type":"ball","seq":N,...}`; also `leaderboard`, `chat`, `summary` messages |
| POST | `/api/matches/:id/predictions` | `{innings,over,bucket}` | **201** prediction; 409 locked or duplicate; 422 invalid; buckets `0-5`, `6-10`, `11+`; scoring 10 / 3 / 0 |
| GET | `/api/matches/:id/leaderboard` | — | `{"leaderboard":[{rank,userId,name,points,settled,exact}],"players"}` |
| POST | `/api/matches/:id/chat` | `{text}` | **201** message; 429 past 5 per 10 s (`Retry-After`); **422** if moderation blocks it |
| POST | `/api/matches/:id/ask` | `{question}` | `{"answer":"..."}` (public, 10 per minute per client) |
| GET | `/api/matches/:id/summaries` | — | `{"summaries":[{game,innings,headline,highlights:[3],source}]}` |
| POST | `/api/matches/:id/simulate` | optional `{event,count}` | admin only: `{"balls":[...]}`; fan 403, anonymous 401 |

<details>
<summary>Ball object, conventions and the additional routes</summary>

- **Ball object** (REST and WebSocket): `{"type":"ball","seq","matchId","game","innings","over","ball","label":"12.3","legal","battingTeam","batter","nonStriker","bowler","runs","runsBat","extras":{type,runs}|null,"boundary","wicket":{kind,playerOut}|null,"freeHit","event":"FOUR"|"SIX"|"WICKET"|null,"marker":"over_end"|"innings_end"|"match_end"|null,"score":{runs,wickets,overs,legalBalls,runRate},"commentary":{"text","source":"ai"|"template"},"ts"}`.
- **`over` is zero-based:** ball `12.3` is `over: 12, ball: 3`; predictions use the same index. A prediction is refused (409) once the over's first delivery, legal or not, has been bowled. Overs never bowled become `void`.
- **WebSocket close codes:** 4400 bad query, 4404 unknown match, 1013 too slow (reconnect with `since`).
- **Accounts:**
  - `GET/PATCH /api/auth/me`;
  - `POST /api/auth/password` (returns a new token and revokes other sessions);
  - `GET /api/auth/me/stats`.
- **Password reset:**
  - `POST /api/auth/forgot` `{email}` returns 202 with the same message whether or not the account exists. It is rate-limited, and returns 503 if email is not configured.
  - `POST /api/auth/reset` `{token,password}`. Links are single use, expire in 30 minutes, and are stored only as SHA-256 hashes.
- **Passkeys (WebAuthn, verified server-side):** `POST /api/auth/passkeys/register/options|verify`, `GET /api/auth/passkeys`, `DELETE /api/auth/passkeys/:id`, `POST /api/auth/passkeys/login/options|verify`.
- **Push:** `GET /api/push/key`, `POST /api/push/subscriptions`, `POST /api/push/unsubscribe`, `GET /api/push/subscriptions`, `POST /api/push/test`.
- **Chat history:** `GET /api/matches/:id/chat?before=&limit=`. Own predictions: `GET /api/matches/:id/predictions`.

</details>

## Security and AI guardrails

- **Passwords:** Argon2id (19 MiB, t=2, p=1), hashed off the event loop. Identical 401 for wrong password and unknown account. Login throttled per account.
- **Tokens and roles:**
  - JWT with an expiry and a token version, checked on every request.
  - Tampered, `alg: none`, expired and wrong-scheme tokens get 401.
  - The role is read from the database on every request, so a demotion applies at once.
- **Input:** strict Pydantic schemas (length limits, enums, bounds), 2 MB body cap, avatar type and size checks, and database CHECK constraints that encode cricket rules (for example, a wide is never a legal ball).
- **Transport and headers:**
  - HTTPS only, with HSTS and `nosniff`, and no `Server` header.
  - CORS is closed to foreign origins; `/.env` and `/.git` are never served.
  - Redis is password-protected and not exposed; only ports 22, 80 and 443 are open.
- **Redis bus:** messages are HMAC-signed, so even a leaked Redis password cannot inject balls or chat.
- **Push:** subscriptions are accepted only for the browsers' push services, so the server cannot be made to call arbitrary URLs.
- **Moderation:**
  - **Layer 1:** a deterministic filter covering profanity, slurs, threats and insults aimed at a person, in English and Hinglish, robust to spacing and leetspeak.
  - **Layer 2:** the AI model, with markup flattened to plain text and deterministic decoding. If the model is unavailable, layer 2 fails open and layer 1 still applies.
- **AI grounding:** see [walkthrough question 2](#walkthrough-questions). AI output is labelled `ai` only after it passes the checks; everything else is labelled `template`.
- **Secrets:** none in the repository or its history. The gitleaks CI job scans every push, and production secrets live only in a root-only `.env` on the server.

## Testing and measured results

| Suite | Result |
|---|---|
| Backend (pytest against real PostgreSQL and Redis; AI mocked) | 481 passed |
| Frontend | `tsc` clean, `oxlint` 0 errors, production build OK |
| Browser auth end-to-end (`frontend/scripts/e2e-auth.mjs`, including passkeys with a virtual authenticator) | 16/16 desktop, 16/16 mobile |
| CI (GitHub Actions: backend, frontend, gitleaks) | green on every commit |

Production measurements on the live site, 27 Dec 2026:

| Check | Result |
|---|---|
| Hostile API probe: auth, validation, role injection, brute force, tokens, bounds, headers, WebSocket abuse | 81/81 pass |
| Delivery cadence, last 12 h | 17,284 gaps: mean 2.499 s, max 2.545 s, 0 over 3 s |
| Sequence integrity | 109,377 balls, 0 duplicates, 0 gaps |
| WebSocket load, 60 clients across 2 instances, 12 reconnects | every ball once and in order; p50 22 ms, p99 70 ms, max 71 ms |
| Chat rate limit, concurrent burst of 7 | 5 × 201, 2 × 429 (`Retry-After: 10`) |
| Moderation set (10 benign, 4 abusive) | 0 false positives, 0 missed, on two runs |
| AI commentary coverage | 30% AI over 6 h before the change (2,618 of 8,640); key deliveries only since 07:59 UTC 27 Dec (first 14 min: 14 of 77 key balls, 4% of all balls) |
| Ask the Match, 50 questions (paraphrases, figures, milestones, chase, adversarial) | factual answers from the router matched the stored data (differences only where a ball landed between snapshot and answer); injection, real-world player and off-topic questions refused; routed answers 0.1 to 0.4 s; questions needing the model often time out (40 s) on the throttled CPU |
| Device and theme sweep (12 routes × 3 viewports × 2 themes) | 0 exceptions, 0 console errors, 0 overflow |

Load test: `python backend/scripts/loadtest.py --url wss://<host>/ws --clients 60 --seconds 60 --churn 12`.

## Deployment

**Live site:** [krikbuzz-9357.eastasia.cloudapp.azure.com](https://krikbuzz-9357.eastasia.cloudapp.azure.com). It runs 24/7, independent of any laptop.

- **Host:** one Azure VM (Standard_B2als_v2: 2 vCPU, 4 GB, Ubuntu 24.04, East Asia) running [deploy/docker-compose.yml](deploy/docker-compose.yml):
  - Caddy, with automatic HTTPS and round-robin load balancing;
  - two FastAPI instances;
  - PostgreSQL 18 and Redis 7;
  - the llama.cpp model server, capped at 1.5 cores at low priority so the simulator and API always come first.
- **Recovery and backups:** every container restarts automatically; nightly `pg_dump` backups are kept for 7 days.
- **First setup:** `deploy/setup.sh`. Secrets are generated on the server and stored in a mode-600 `.env`.
- **Updates:** `git archive HEAD | ssh <vm> 'cd ~/krikbuzz && tar -xzf - && sudo sh deploy/update.sh'`. This is a rolling restart, one API instance at a time, with a measured maximum gap of 2.501 s.
- **Why a local model:** Groq and Gemini refuse requests from the VM's region, and the app never routes around regional restrictions. The student subscription has no Azure OpenAI quota, and Mistral now needs a paid plan, so production AI is an open-weights model on the same VM at no cost.

## Known limitations

- **AI commentary coverage is low.** The only free, region-allowed option is a 1.5B model on the VM's CPU.
  - **Speed.** At full speed it takes about 4 to 5 s per line, against a ball every 2.5 s, and about half of its lines fail the outcome checks. That gave about 30% AI lines, the rest labelled templates.
  - **CPU credits.** The model ran above the burstable VM's CPU baseline around the clock. On 27 Dec a CPU micro-benchmark on the VM ran about 6x slower than its processor should, and the model fell to about 1 to 2 tokens/s, consistent with exhausted CPU credits.
  - **Current setting.** Production now runs `COMMENTARY_KEY_ONLY=1`: AI lines are written only for FOUR, SIX and WICKET, and every other ball gets a labelled template.
  - **CPU cap.** Azure Metrics confirmed 0 CPU credits. The model is now capped at 0.40 CPU (`LLM_CPUS`), so the VM runs at about 26% of 2 vCPUs, under its ~30% baseline, and credits can rebuild. This also raised generation from about 1 to 2.5 tokens/s to about 4 to 6, because there is less throttling contention.
  - **Tried on 27 Dec:** other prompts, a lower temperature and parallel requests. None raised coverage; parallel requests made it worse and were reverted.
  - **Path forward.** A larger, hosted or GPU-backed model would raise coverage without changing the design, because the provider chain is already configurable.
- **Commentary ceiling at the CPU cap.** Production logs show the capped model reading 6.4 tokens/s and writing 2.0 tokens/s, about 25 s per line, against a ball every 2.5 s. Even a 10-word line would take about 8 s, so an AI line for every ball needs roughly 10x this CPU. Shorter lines were tried on 27 Dec, did not raise coverage, and were reverted.
- **Ask questions that need the model** (outside the deterministic router) can time out and say the service is busy while the CPU is throttled. The router answers the common questions in under 1 s, from stored data.
- **Not yet tested on real devices:** push delivery to a phone, voice recognition, PWA installation and touch scrolling. They were verified in headless Chrome or with emulated devices only.
- **The match is simulated.** There is no real-world cricket feed, by design, so Ask only knows this match.
- **Single-VM hosting.** It is a single point of failure at the infrastructure level; the [100,000-fan answer](#walkthrough-questions) describes the path beyond it.

## AI usage log

AI assistance is recorded session by session in [AI_USAGE.md](AI_USAGE.md), along with what was verified by hand. Progress notes and verification history: [PROJECT_PROGRESS.md](PROJECT_PROGRESS.md).

## Author

Built by **Aditya Das** for the AccioJob India AI Open Round 2 (Full Stack, Build track).
