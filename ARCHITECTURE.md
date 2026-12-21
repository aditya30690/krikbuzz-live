# Architecture

## Overview
```
Browser ──HTTPS / WSS──► Caddy (TLS, static UI, load balancer)
                           ├─► api-1 (FastAPI) ─┐
                           └─► api-2 (FastAPI) ─┼─► PostgreSQL  (source of truth)
                                                └─► Redis       (pub/sub fan-out, rate limits)
Exactly one instance (the holder of a lease in `match_state`) runs the simulator and AI workers.
```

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
| Moderation layer 1 is deterministic (normalised word/threat filter) | Instant and always available; the AI layer (Phase 6) adds context, this remains the fallback |
| AI work is asynchronous and never blocks the ball feed | Balls go out immediately; commentary follows as a separate message |
| AI answers built only from a structured facts object computed by SQL | Grounding; deterministic fallbacks are labelled as such |

## Data model (migrations 0001 users, 0002 matches/match_state/games/balls)
| Table | Purpose / key constraints |
|---|---|
| `users` | email unique, argon2id hash, `role` CHECK in (`fan`,`admin`) |
| `matches` | `id` slug PK (`demo`, seeded by migration) |
| `match_state` | one row per match: `last_seq`, `game_no`, engine state (JSONB), `leader`/`lease_until`; the lock point for balls and (Phase 5) predictions |
| `games` | PK `(match_id, game_no)`; batting_first, started/ended, result. Each loop of `demo` is a new game |
| `balls` | PK `(match_id, seq)`, FK to games; innings, over (0-based, 0-19), ball (1-6), legal, batter/non-striker/bowler (roster indexes), runs_bat, extra_type/runs, boundary, wicket, free_hit, score after, marker. 11 CHECK constraints encode cricket rules (e.g. a wide is never legal, only run-outs on free hits) |
| `commentary` | PK `(match_id, seq)`; text, source (`llm` / `template`) |
| `predictions` | UNIQUE `(user_id, match_id, game_no, innings, over)`; CHECKs on bucket, over range, status (`pending`/`settled`/`void`), points in (0,3,10), settled ⇔ points set |
| `chat_messages` | identity PK, match, user, text 1-280 chars (CHECK) |
| `innings_summaries` | PK `(match_id, game_no, innings)`; three grounded highlights |
| `push_subscriptions` | endpoint unique, keys, user_id |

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
| POST | `/api/matches/:id/simulate` | admin only | 403 for fans |

Authenticated routes use `Authorization: Bearer <token>`. Errors are `{"detail": "..."}`.
`over` is zero-based (ball `12.3` → `over: 12`, `ball: 3`). Bucket scoring: exact 10, adjacent 3, otherwise 0.

## Free-tier capacity (checked 2026-12-21)
| Service | Free limit | Our need until 31 Jan 2027 | Verdict |
|---|---|---|---|
| Neon Postgres | 100 CU-hours/month, 1 GB storage, 5 GB egress/month | 24/7 writes keep the 0.25 CU minimum awake: ~186 CU-h/month. Storage ~190 B/ball × ~1.4M ≈ 270 MB (+ commentary later) | **Compute exceeds free tier** for production; fine for development with idle pause |
| Redis Cloud Essentials free (Singapore, Redis 8.8, no TLS) | 30 MB, ~30 connections, ~100 ops/s, ~5 GB/month bandwidth (third-party figures, verify in console) | ~35k publishes/day × ~0.8 KB × (1 publish + 2 subscribers) ≈ 2.5 GB/month; 2 instances × ~3 connections | Fits |
| Upstash Redis free | 500K commands/month | ~1.05M publishes/month | Does not fit |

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
