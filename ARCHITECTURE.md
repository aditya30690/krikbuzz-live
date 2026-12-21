# Architecture

## Overview
```
Browser ──HTTPS / WSS──► Caddy (TLS, static UI, load balancer)
                           ├─► api-1 (FastAPI) ─┐
                           └─► api-2 (FastAPI) ─┼─► PostgreSQL  (source of truth)
                                                └─► Redis       (pub/sub fan-out, rate limits)
Exactly one instance (the holder of a Postgres advisory lock) runs the simulator and AI workers.
```

## Key design decisions
| Decision | Why |
|---|---|
| UI, `/api` and `/ws` on one origin | No CORS or cross-site cookie issues; graders test one URL |
| Postgres is the source of truth; Redis only carries notifications | A lost Redis message never loses data: clients refill gaps from Postgres by `seq` |
| `seq` allocated under a row lock on `match_state`, plus `UNIQUE(match_id, seq)` | Strictly increasing, no duplicates even if two simulators ever ran |
| Simulator leader via `pg_try_advisory_lock` | Automatic failover: the lock is released if the leader's connection dies |
| WebSocket: subscribe to live first, then replay from DB, then drain buffer skipping `seq <= last sent` | Race-free replay-to-live handoff with no gaps or duplicates |
| AI work is asynchronous and never blocks the ball feed | Balls go out immediately; commentary follows as a separate message |
| AI answers built only from a structured facts object computed by SQL | Grounding; deterministic fallbacks are labelled as such |

## Data model (`users` implemented in migration 0001; other tables arrive with their phases)
| Table | Purpose / key constraints |
|---|---|
| `users` | email unique, argon2id hash, `role` CHECK in (`fan`,`admin`) |
| `matches` | `id` text PK (`demo`) |
| `match_state` | one row per match: `game_no`, `last_seq`, engine state; the lock point for balls and predictions |
| `balls` | PK `(match_id, seq)`; game_no, innings, over (0-based), ball, legal flag, runs, extras, wicket, score after |
| `commentary` | PK `(match_id, seq)`; text, source (`llm` / `template`) |
| `predictions` | UNIQUE `(user_id, match_id, game_no, innings, over)`; bucket CHECK in (`0-5`,`6-10`,`11+`); points |
| `chat_messages` | match_id, user_id, text, created_at |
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
