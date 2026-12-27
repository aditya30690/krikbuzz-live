# Architecture

Krikbuzz Live is one always-on match centre: a simulated T20 bowls a delivery every 2.5 s, every fan receives it over a WebSocket within a second, and every feature (predictions, chat, AI commentary, Ask the Match, innings summaries, push alerts) is derived from the same stored ball-by-ball record. The diagrams below describe the production system as deployed.

## System overview
```mermaid
flowchart LR
    subgraph Client["Browser / installed PWA"]
        UI["React 19 SPA<br/>three.js landing"]
        SW["Service worker<br/>app shell + saved scorecard"]
    end
    subgraph VM["Azure VM, Docker Compose"]
        Caddy["Caddy<br/>TLS, static UI,<br/>round-robin /api and /ws"]
        API1["api1 (FastAPI)<br/>simulator lease holder"]
        API2["api2 (FastAPI)<br/>standby, serves fans"]
        PG[("PostgreSQL 18<br/>source of truth")]
        RD[("Redis 7<br/>pub/sub bus, rate limits")]
        LLM["llama.cpp<br/>Qwen2.5-1.5B (CPU)"]
    end
    Push["Browser push services<br/>FCM, Mozilla, Apple, Windows"]
    Mail["Gmail SMTP<br/>reset links"]
    UI -- "HTTPS + WSS" --> Caddy
    Caddy --> API1 & API2
    API1 & API2 --> PG
    API1 & API2 <--> RD
    API1 & API2 --> LLM
    API1 -. "wicket alerts (VAPID)" .-> Push
    API1 & API2 -. "password reset" .-> Mail
    Push -.-> SW
```
Exactly one instance holds the simulator lease (a row in `match_state`) and runs the simulator and the AI commentary planner; either instance serves REST and WebSockets. If the leader dies, the other takes the lease within about 6 s (measured 6.6 s after a hard kill); a rolling deploy hands it over cleanly (measured max gap 2.501 s).

## Live delivery pipeline
```mermaid
sequenceDiagram
    autonumber
    participant Sim as Simulator (lease holder)
    participant PG as PostgreSQL
    participant Bus as Redis pub/sub
    participant Hub as WebSocket hub (each instance)
    participant Fan as Fan browser
    loop every 2.5 s, fixed-rate with catch-up
        Sim->>PG: BEGIN, lock match_state, check the lease (fencing)
        Sim->>PG: INSERT ball (seq = last_seq + 1), commentary, settle predictions if the over ended
        Sim->>PG: COMMIT
        Sim->>Bus: publish ball (HMAC-signed)
        Bus->>Hub: ball
        Hub->>Hub: drop seq already sent, refill gaps from PostgreSQL
        Hub->>Fan: {"type":"ball","seq":N,...} serialised once per instance
    end
```

## WebSocket reconnect and replay
```mermaid
sequenceDiagram
    participant Fan as Fan (last seen seq = 120)
    participant API as API instance
    participant PG as PostgreSQL
    Fan->>API: connect /ws?matchId=demo&since=120
    API->>API: subscribe to live balls first and buffer them
    API->>Fan: {"type":"hello","lastSeq":131}
    API->>PG: SELECT balls WHERE seq > 120 ORDER BY seq
    API->>Fan: balls 121 to 131 in order (replay)
    API->>Fan: buffered live balls, skipping seq <= 131
    API->>Fan: {"type":"live"}, then each new ball
    Note over Fan: The client ignores any seq it already has, and fetches GET /balls?since= if it sees a gap
```

## AI commentary and grounded Q&A
```mermaid
flowchart TB
    subgraph Commentary["Commentary (look-ahead, never on the feed's critical path)"]
        P["Planner on the lease holder"] --> Proj["Project the next deliveries<br/>(deterministic RNG seeded by match and seq)"]
        Proj --> M1["Local LLM: one sentence per delivery, JSON schema"]
        M1 --> G{"Grounding checks<br/>numbers in the ball data, only involved players,<br/>outcome true (no invented boundary or wicket)"}
        G -- pass --> C["Cache line by ball fingerprint"]
        G -- fail --> T["Labelled template line"]
        C --> Bowl["At bowl time: same fingerprint, so the line is stored<br/>in the ball's own transaction with source = ai"]
        T --> Bowl2["source = template"]
    end
    subgraph Ask["Ask the Match"]
        Q["Question (1 to 300 chars)"] --> R{"Deterministic router<br/>score, wickets, figures, milestones,<br/>required rate, last over, strike"}
        R -- matched --> A1["Exact answer computed from stored balls"]
        R -- not matched --> F["Numbered facts F1..Fn built from stored balls"]
        F --> M2["Local LLM must answer from the facts and cite their ids"]
        M2 --> V{"Every number and name<br/>in the answer is in the cited facts?"}
        V -- yes --> A2["Answer"]
        V -- no --> X["Refusal: the data cannot support it"]
    end
```
Fans' Ask and moderation requests pre-empt background commentary on the model, so a fan never waits behind a batch. Innings summaries (G2) choose their three highlights deterministically from the scorecard; the model only rephrases each one, and a rewrite must keep exactly its source numbers and names.

## Authentication and roles
```mermaid
flowchart LR
    S["POST /api/auth/signup"] --> H["Argon2id hash"] --> U[("users<br/>role = fan")]
    L["POST /api/auth/login<br/>(10 attempts / 5 min)"] --> J["JWT: sub, ver, exp"]
    J --> Req["Authorization: Bearer"]
    Req --> D{"Token valid and<br/>ver = users.token_version?"}
    D -- no --> E401["401"]
    D -- yes --> Role{"Role read from the database<br/>on every request"}
    Role -- fan --> Fan["predictions, chat, profile, push"]
    Role -- admin --> Admin["POST /simulate, /admin"]
    Role -- "fan on an admin route" --> E403["403"]
```
Signup never accepts a role; the admin is seeded from server configuration. Password change and reset bump `token_version`, which signs out every existing session.

## Prediction locking and scoring
```mermaid
stateDiagram-v2
    [*] --> open: over not started
    open --> pending: POST prediction (201)
    open --> locked: first delivery of the over commits
    pending --> settled: last ball of the over commits (same transaction)
    pending --> void: innings ends before the over is bowled
    locked --> [*]: new predictions get 409
    settled --> [*]: exact bucket 10, adjacent 3, else 0
```
A prediction takes a shared lock on `match_state` and each delivery takes an exclusive one, so a prediction can never be stored after its over's first ball. `UNIQUE (user, match, game, innings, over)` makes one pick per fan per over, even under concurrent requests.

## Data model
```mermaid
erDiagram
    users ||--o{ predictions : makes
    users ||--o{ chat_messages : writes
    users ||--o{ passkeys : registers
    users ||--o{ password_resets : requests
    users ||--o{ auth_challenges : "WebAuthn"
    users ||--o{ push_subscriptions : subscribes
    matches ||--|| match_state : "lock point, lease"
    matches ||--o{ games : loops
    games ||--o{ balls : contains
    balls ||--|| commentary : "one line each"
    games ||--o{ innings_summaries : "per innings"
    matches ||--o{ predictions : on
    matches ||--o{ chat_messages : in
    users {
        uuid id PK
        text email UK
        text password_hash
        text role "fan | admin"
        int token_version
    }
    match_state {
        text match_id PK
        bigint last_seq
        int game_no
        jsonb engine_state
        text leader
        timestamptz lease_until
    }
    balls {
        text match_id PK
        bigint seq PK
        int game_no FK
        smallint innings
        smallint over "0-based"
        smallint ball
        bool legal
        smallint runs_bat
        text wicket
    }
    commentary {
        text match_id PK
        bigint seq PK
        text text
        text source "llm | template"
    }
    predictions {
        uuid user_id FK
        int game_no
        smallint innings
        smallint over
        text bucket "0-5 | 6-10 | 11+"
        text status "pending | settled | void"
        smallint points "0 | 3 | 10"
    }
    chat_messages {
        bigint id PK
        uuid user_id FK
        text text "1-280 chars"
    }
    innings_summaries {
        text match_id PK
        int game_no PK
        smallint innings PK
        jsonb highlights "3"
    }
```

## Azure deployment
```mermaid
flowchart TB
    Internet(("Internet")) -- "443 / 80 only" --> NSG["Network security group<br/>22, 80, 443"]
    NSG --> VMbox
    subgraph VMbox["Standard_B2als_v2: 2 vCPU, 4 GB, Ubuntu 24.04, East Asia, 64 GB Premium SSD"]
        direction LR
        web["web: Caddy + built SPA<br/>Let's Encrypt certificate"]
        a1["api1"]
        a2["api2"]
        pg[("postgres<br/>nightly pg_dump, 7 days")]
        rd[("redis<br/>password, not exposed")]
        llm["llm: llama.cpp<br/>CPU-capped, low priority"]
        web --> a1 & a2
        a1 & a2 --> pg & rd & llm
    end
    Dev["Developer laptop"] -- "git archive over SSH<br/>deploy/update.sh (rolling)" --> VMbox
```
Every container has `restart: unless-stopped` and a health check, so the site runs without the developer's laptop and recovers after a VM reboot.

## Key design decisions
| Decision | Why |
|---|---|
| UI, `/api` and `/ws` on one origin | No CORS or cross-site cookie issues; graders test one URL |
| Postgres is the source of truth; Redis only carries notifications | A lost Redis message never loses data: clients refill gaps from Postgres by `seq` |
| `seq` allocated under a row lock on `match_state`, plus `UNIQUE(match_id, seq)` | Strictly increasing, no duplicates even if two simulators ever ran |
| Simulator leader via a lease (`leader`, `lease_until`) in the locked `match_state` row, using the DB clock | Bounded failover (lease 5 s + 1 s poll; measured 6.6 s after a hard kill) even if a leader dies without closing its connection; every tick re-checks the lease under the row lock (fencing), so a stalled old leader cannot bowl; clean shutdown hands over at once |
| WebSocket: subscribe to live first, then replay from DB, then drain buffer skipping `seq <= last sent` | Race-free replay-to-live handoff with no gaps or duplicates |
| Hub per instance: dedupe by seq, refill gaps from Postgres, stall watchdog (interval + 0.75 s) | Lost Redis messages, out-of-order publishes and Redis outages degrade to DB catch-up instead of missing balls |
| Bus messages HMAC-signed (key derived from JWT_SECRET) | Redis Cloud free has no TLS (verified: `rediss://` refused), so the Redis password travels in plaintext; a leaked Redis password still cannot inject fake balls or chat |
| One serialised string per event shared by all sockets; bounded per-client queue (512) | O(1) JSON work per ball; a stuck client is disconnected (1013) and replays via `since`, never blocking others |
| Prediction window checked under `FOR SHARE` on `match_state`; deliveries take `FOR UPDATE` | A prediction can never be stored after its over's first ball commits |
| Settlement in the same transaction as the ball that ends the over | Every accepted prediction is settled exactly once; no settlement job to fail |
| Rate limits: atomic Redis Lua sliding window on the Redis clock | Correct across instances without clock skew; one command per attempt |
| Moderation layer 1 is deterministic (normalised word/threat filter) | Instant and always available; the AI layer adds context, this remains the fallback |
| Commentary by look-ahead: the simulator is deterministic (RNG seeded by match and seq), so the leader projects the next 90 deliveries and gets all their lines in ONE AI call; at bowl time the line is matched by an exact fingerprint and stored in the ball's transaction | Every ball has commentary on the same message with zero added latency; ~384 calls/day instead of ~34,500. An admin-forced ball changes the future: stale lines are dropped and labelled templates fill in until the next batch |
| AI commentary lines are checked per ball: every number (digits or words like "fifty") must be in that ball's data, no uninvolved player may be named, the bowler is never credited with a shot, the team total never presented as a player's score | Ungrounded lines are rejected (measured 71-79% accepted live) and replaced by `source:"template"` lines |
| Ask the Match: deterministic router for common questions, else the LLM gets ONLY numbered facts (F1..Fn computed from stored balls) and must cite the ids it used; every number and player in the answer must appear in the cited facts | No invented statistics; anything unverifiable becomes an honest refusal. Answers cached per data version |
| Innings summary: 3 highlights chosen deterministically (top scorer, best bowler, most expensive over), the AI only rephrases; each rewrite must keep exactly the numbers and players of its source | G2 grounded by construction; idempotent insert (primary key + ON CONFLICT) so 2 instances never duplicate |
| AI provider chain per task: optional Mistral / Azure OpenAI / local llama.cpp lead when configured, then Groq, then Gemini; overall time budget per request; 429 benches a model for `retry-after`; a daily reserve keeps shared models for Ask; keys absent → AI off, templates on | Free-tier quotas are never exceeded and AI outages degrade to labelled deterministic output, never to errors |
| Moderation AI runs after the local filter with a 2.5 s budget and fails open | Chat stays responsive; unambiguous abuse is still always blocked by layer 1 |

## Data model (migrations 0001 users, 0002 matches/match_state/games/balls, 0003 predictions/chat, 0004 commentary/innings_summaries, 0005 accounts/passkeys, 0006 push_subscriptions)
| Table | Purpose / key constraints |
|---|---|
| `users` | email unique, argon2id hash, `role` CHECK in (`fan`,`admin`); `token_version` (JWT `ver`, bumped on password change/reset), `avatar` (data URL, CHECK ≤120 kB), `favorite_team`, `prefs` JSONB |
| `password_resets` | SHA-256 token hash unique, expires_at, used_at (single use) |
| `passkeys` | credential_id unique, public key, sign_count, transports |
| `auth_challenges` | single-use WebAuthn challenges, 5-minute expiry |
| `matches` | `id` slug PK (`demo`, seeded by migration) |
| `match_state` | one row per match: `last_seq`, `game_no`, engine state (JSONB), `leader`/`lease_until`; the lock point for balls and (Phase 5) predictions |
| `games` | PK `(match_id, game_no)`; batting_first, started/ended, result. Each loop of `demo` is a new game |
| `balls` | PK `(match_id, seq)`, FK to games; innings, over (0-based, 0-19), ball (1-6), legal, batter/non-striker/bowler (roster indexes), runs_bat, extra_type/runs, boundary, wicket, free_hit, score after, marker. 11 CHECK constraints encode cricket rules (e.g. a wide is never legal, only run-outs on free hits) |
| `commentary` | PK `(match_id, seq)`; text, source (`llm` / `template`) |
| `predictions` | UNIQUE `(user_id, match_id, game_no, innings, over)`; CHECKs on bucket, over range, status (`pending`/`settled`/`void`), points in (0,3,10), settled ⇔ points set |
| `chat_messages` | identity PK, match, user, text 1-280 chars (CHECK) |
| `innings_summaries` | PK `(match_id, game_no, innings)`; three grounded highlights |
| `push_subscriptions` | endpoint unique (https, push-service allow-list), p256dh/auth keys, user_id; failures counter (pruned at 5, or at once on 404/410) |

## API contract
| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/api/health` | — | `{"status":"ok"}` |
| POST | `/api/auth/signup` | `{email,password,name}` | `{"token":"...","user":{...}}` |
| POST | `/api/auth/login` | `{email,password}` | `{"token":"...","user":{...}}` |
| GET | `/api/matches` | — | `{"matches":[...]}` |
| GET | `/api/matches/:id/balls?since=seq` | — | `{"balls":[...]}` (seq > since, ascending) |
| WS | `/ws?matchId=id&since=seq` | — | messages; balls are `{"type":"ball","seq":N,...}` |
| POST | `/api/matches/:id/predictions` | `{innings,over,bucket}` | prediction object |
| GET | `/api/matches/:id/leaderboard` | — | `{"leaderboard":[...]}` |
| POST | `/api/matches/:id/chat` | `{text}` | message object; 422 if blocked, 429 if rate-limited |
| POST | `/api/matches/:id/ask` | `{question}` | `{"answer":"..."}` |
| GET | `/api/matches/:id/summaries` | — | `{"summaries":[...]}` (3 highlights each) |
| POST | `/api/matches/:id/simulate` | admin only | 403 for fans |

Account, password-reset and passkey routes are listed in the README; they add fields and routes without changing the contract above.

## Frontend
One WebSocket per tab (`lib/liveFeed.ts`: replay from `since`, dedupe, gap refill, backoff reconnect) feeds a React context; scorecards and charts are derived from stored balls only. If the API is unreachable the page retries with backoff and says so. FOUR/SIX/WICKET celebrations are driven only by genuinely live balls (`fx` in the live context: never history, replays or reconnect catch-up; the last celebrated seq is kept per tab): a 1.8 s full-screen moment on the Live Arena (input passes through it), at most one per 15 s, compact scoreboard chips in between; level Full/Minimal/Off stored per device and in the account. The 3D build runs each heavy step only after a short pause in scrolling or touch (`lib/quiet.ts`), so it never lands mid-gesture. index.html paints a static landing shell (hero + full story height) before any JavaScript, so the first scroll always moves the page; React replaces it in place. The landing's 3D scene is code-split and only loads on capable devices; still images rendered from it are reused as page art.

## Push, PWA and voice
- **Push:** `GET /api/push/key`, `POST /api/push/subscriptions` (auth), `POST /api/push/unsubscribe`, `GET /api/push/subscriptions`, `POST /api/push/test` (3/min). `services/webpush.py` implements RFC 8291 aes128gcm encryption and RFC 8292 VAPID (ES256 via PyJWT + cryptography). `services/alerts.py` is a simulator listener: only the instance that bowled the ball sends, so with 2 instances each wicket is pushed once; sending runs in a background task (16 concurrent, 10 s timeout) and never touches the feed. TTL 300 s, urgency high.
- **PWA:** `public/manifest.webmanifest`; `pwa/sw.template.js` is turned into `sw.js` at build time with the precache list (shell, Latin fonts, icons, images; the three.js chunk is cached on first use). Navigation is network-first with the cached shell as fallback; static files cache-first; `/api` and `/ws` bypass the worker. The page itself stores the current game's balls (`kb.scorecard.v1`, ~100–300 balls) every 15 s while live; that snapshot is only shown when the server is unreachable, labelled with its save time.
- **Voice:** Web Speech API recognition in the page (interim text into the box, final text is asked); optional `speechSynthesis` reading of answers to spoken questions.

Authenticated routes use `Authorization: Bearer <token>`. Errors are `{"detail": "..."}`.
`over` is zero-based (ball `12.3` → `over: 12`, `ball: 3`). Bucket scoring: exact 10, adjacent 3, otherwise 0.

## Free-tier evaluation (checked 21 Dec 2026; production now self-hosts Postgres, Redis and the model on the VM)
| Service | Free limit | Our need until 31 Jan 2027 | Verdict |
|---|---|---|---|
| Neon Postgres | 100 CU-hours/month, 1 GB storage, 5 GB egress/month | 24/7 writes keep the 0.25 CU minimum awake: ~186 CU-h/month. Storage ~190 B/ball × ~1.4M ≈ 270 MB (+ commentary later) | **Compute exceeds free tier** for production; fine for development with idle pause |
| Redis Cloud Essentials free (Singapore, Redis 8.8, no TLS) | 30 MB, ~30 connections, ~100 ops/s, ~5 GB/month bandwidth (third-party figures, verify in console) | ~35k publishes/day × ~0.8 KB × (1 publish + 2 subscribers) ≈ 2.5 GB/month; 2 instances × ~3 connections | Fits |
| Upstash Redis free | 500K commands/month | ~1.05M publishes/month | Does not fit |
| Groq free (measured from response headers on this account) | 100 requests/day and 8,000 tokens/min **per model** (gpt-oss-20b, gpt-oss-120b, qwen3.8-27b; safeguard-20b: 2,000 TPM) | Commentary ~384 batches/day × ~4.4K tokens (measured, 2.7 s); Ask/summary/moderation calls are few (router and caches answer most) | Groq covers ~190 batches/day on 2 models; the rest falls to Gemini, then labelled templates. Never paid: no billing configured |
| Local Qwen2.5-1.5B-Instruct on llama.cpp (production; on the VM, no cost) | CPU-bound: about 24 prompt tokens/s and 12 generated tokens/s on 1.5 capped cores; 4 slots keep each task's system prompt cached | Commentary 1 ball per call, planned 4 balls ahead (since 27 Dec only for FOUR/SIX/WICKET: `COMMENTARY_KEY_ONLY`, after the VM ran out of CPU credits); moderation ~4 s; Ask 30 to 45 s; summaries 3 calls of about 8 to 20 s | Fits; Ask/moderation pre-empt background calls, and every output is checked (outcome rules, cited facts, kept numbers and names) before it is labelled AI. Mistral (now pay-as-you-go only) is not used |
| Gemini API free (flash-lite models) | Daily limits not published for this account; verified working: gemini-3.5-flash-lite, gemini-3.1-flash-lite | Fallback for the remaining commentary batches | Unverified ceiling; if hit, templates (labelled) |

## Trade-offs
| Choice | Trade-off |
|---|---|
| Tables in schema `krikbuzz`, not `public` | Hosted Postgres providers may auto-expose `public` over an HTTP API; a private schema keeps password hashes off it |
| Direct (session) DB endpoint required; pooled `-pooler`/6543 URLs rejected at startup | Transaction poolers share sessions between clients, breaking `search_path`, advisory locks and prepared statements (observed on Neon during Phase 2) |
| `search_path` set by an autocommitted `SET` on connect | Startup parameters are dropped by Neon's proxy, and a `SET` inside a transaction is undone by rollback |
| TLS with full certificate + hostname verification for remote DBs | Slightly stricter than `sslmode=require`; blocks man-in-the-middle |
| Role read from DB on every request (not trusted from JWT) | One indexed lookup per request; demotions apply instantly |
| Argon2id 19 MiB / t=2 / p=1, hashed in a thread pool | OWASP baseline; low memory for small containers; never blocks the event loop |
| Signup returns 201 | HTTP-correct for resource creation; login returns 200 |
| Ball interval 2.5 s on a fixed-rate schedule (config rejects > 3 s) | Margin under the 3 s rule; DB latency does not accumulate. ~35k rows/day, so rows are kept compact (smallints, roster indexes instead of names) |
| RNG seeded by `match:seq` | Deterministic, reproducible deliveries regardless of which instance bowls |
| Engine state stored as JSONB in `match_state` | Restart resumes instantly without replaying history; balls remain the source of record |
| No innings/match breaks | Keeps "a delivery at least every 3 s" true at all times; the next game starts on the next tick |

## Walkthrough notes
**Missed-ball recovery.** Every delivery has a strictly increasing integer `seq`, written in the same transaction as the ball. A client keeps the last `seq` it rendered and connects with `/ws?matchId&since=<seq>`; the server replays everything after it from Postgres before switching to live messages, handing over under a lock so a ball bowled during replay is neither lost nor sent twice. The client drops any `seq` it already has and refills a gap via `GET /balls?since=`. Load tests confirm zero gaps and zero duplicates across reconnect churn and across two instances.

**AI grounding.** The model never sees free text it could invent from: it gets a verified-facts block built from stored balls (score, batter/bowler figures, the delivery itself). Each generated line is checked: every number (digits and number words) and every player name must appear in the facts, with role checks (a bowler is not credited with a shot). Lines that fail are replaced by labelled templates. Ask the Match routes common questions to exact computed answers; AI answers must cite facts that verify, otherwise the reply says the data cannot support it. Limitations: phrasing can be generic; free-tier quotas mean some commentary is template-labelled; only this match's data is known.

**Scaling to 100,000 fans.** Instances are stateless apart from their WebSocket hub: one simulator leader (lease in Postgres) bowls; each ball is published once on the HMAC-signed Redis bus, and every instance fans it out to its own sockets, so DB load does not grow with fans. For 100k: about 10–20 instances behind a load balancer with sticky WebSockets (each ~5–10k sockets), Redis with TLS in the same region, Postgres read replica for replays and leaderboards, per-message pre-serialised JSON (encoded once per instance), CDN for the static frontend, chat/predictions rate-limited per user (already), and AI calls independent of audience size (one commentary batch per window, cached answers).

**Landing performance.** One rAF-throttled scroll handler writes transforms/opacity only; the WebGL loop pauses off-screen and on hidden tabs, adapts pixel ratio to frame time, and pre-compiles the second scene so the cut never hitches.

**What breaks first at 100,000 fans.** In order: (1) a single instance's WebSocket fan-out (one Python event loop, ~5–10k sockets before send latency nears the 1 s budget) → add instances; (2) reconnect storms after a deploy or network blip, all replaying from Postgres at once → replay recent balls from an in-memory/Redis ring buffer and jitter client back-off (already randomised); (3) Postgres connections from many instances → pooler for read paths, the leader keeps its direct session; (4) chat/prediction write bursts at over boundaries → already rate-limited per fan, batch leaderboard recomputation. AI cost does not scale with fans.

**How the services fit together.** The simulator leader (Postgres lease) bowls a ball every 2.5 s and writes ball + score + pre-generated AI commentary in one transaction, then publishes it on the HMAC-signed Redis bus. Every API instance subscribes and pushes it to its WebSocket clients; reconnecting clients replay from Postgres by `seq`. REST serves history, predictions (locked when the over starts, scored when it ends), chat (rate limit → moderation → bus) and Ask (computed facts → optional verified AI answer). Push alerts are a simulator listener on the instance that bowled.

**Cadence margin.** Idle measurement: median 2.5 s, max 2.75 s. Under heavy local load against a remote DB, gaps up to 9 s were seen; production must run the API and Postgres in the same region (or lower the interval to 2.0 s for more slack at +25 % storage).

## Production deployment
One Azure VM (2 vCPU / 4 GB) runs the whole stack with Docker Compose: Caddy terminates TLS (Let's Encrypt) and round-robins `/api` and `/ws` across two API instances (health-checked), and serves the built SPA. Postgres and Redis run on the same host, so the simulator leader's commit-and-publish takes well under a millisecond of network time; this is what keeps the delivery gap at 2.5 s (measured max 2.53 s over 24 h). Redis is password-protected and not exposed; only ports 22/80/443 are open. Containers restart automatically, and a cron job keeps 7 days of `pg_dump` backups. Groq and Gemini refuse the VM's region, so production AI runs a local open-weights model (Qwen2.5-1.5B on llama.cpp, CPU-capped, low priority) on the same VM; nothing routes around a provider's regional restrictions, and labelled templates cover any gap. Deploys are rolling (`deploy/update.sh`): one API instance restarts at a time, the other keeps the simulator lease, and the standby polls the lease every 0.25 s, so a hand-over stays inside the 3 s delivery budget (measured max 2.501 s).
