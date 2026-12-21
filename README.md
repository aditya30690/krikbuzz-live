# Krikbuzz Live

AI-powered real-time cricket match centre: an always-live simulated match, ball-by-ball WebSocket feed with gap-free replay, over predictions with a live leaderboard, moderated fan chat, grounded AI commentary and Q&A, all wrapped in a cinematic scroll-driven 3D landing.

> Status: **Phase 2 (database + auth)** complete. See the feature table below; nothing is marked done until it is tested.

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
npm run dev                   # http://localhost:5173, proxies /api and /ws to :8000
```

Tests: `cd backend && pytest -q` (DB tests use a throwaway schema; skipped if no DATABASE_URL) · Lint: `ruff check .` and `cd frontend && npm run lint`.

## Environment
All configuration is via environment variables; see [.env.example](.env.example). No secrets are committed. In production the API refuses to start without a strong `JWT_SECRET`.

## API conventions
- `POST /api/auth/signup` → **201**, `POST /api/auth/login` → **200**; both `{"token","user":{id,email,name,role,createdAt}}`. `name` is optional (defaults to the email prefix); passwords 8–128 chars. `GET /api/auth/me` → `{"user":{...}}`.
- Auth errors: 401 (missing/invalid/expired token, wrong credentials), 403 (not admin), 409 (email taken), 422 (validation; FastAPI's list-form `detail`).
- JSON keys are camelCase.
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
| M2 | Always-live `demo` match simulator | Planned (Phase 3) |
| M3 | WebSocket fan-out, replay on reconnect | Planned (Phase 4) |
| M4 | Predictions and leaderboard | Planned (Phase 5) |
| M5 | Fan chat, rate limit, moderation | Planned (Phase 5/6) |
| M6 | AI commentary, Ask the Match | Planned (Phase 6) |
| M7 | Responsive, accessible UI | Planned (Phase 7) |
| G1 | Redis scaling across 2 instances | Planned (Phase 4) |
| G2 | AI innings summary | Planned (Phase 6) |
| B | Push notifications, PWA, voice Ask | Planned (Phase 8) |

## Test logins
Published with the live site (Phase 10). Admins come only from server config (`ADMIN_EMAIL`/`ADMIN_PASSWORD`); signup always creates fans.

## Live site
Provided in Phase 10.

## AI usage
See [AI_USAGE.md](AI_USAGE.md).
