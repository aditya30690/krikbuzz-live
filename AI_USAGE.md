# AI Usage Log

AI development tools are permitted in this competition. This log records what AI generated and how it was verified. It is updated every phase.

Tool: Claude Code (Anthropic, model Claude Opus 5.5), used in VS Code.

| Date | Phase | What the AI did | How it was verified |
|---|---|---|---|
| 2026-12-21 | 0 | Drafted the requirements analysis, architecture, data model, test strategy, hosting and risk plan. Developer reviewed it and changed: zero-based overs, managed cloud services before local installs, AI commentary required for every ball, grounding on structured facts, every ball to reach every client within 1 s. | Plan reviewed and corrected by the developer before any code was written. |
| 2026-12-21 | 1 | Scaffolded the monorepo (Vite React TS template, FastAPI app, settings, health endpoint, contract tests, Dockerfiles, Caddyfile, compose file, CI, docs). Extracted 2 contact-sheet frames from the developer's reference video with ffmpeg to study typography and transitions (frames deleted, video git-ignored). | `pytest` (3 passed), `ruff check`, `oxlint`, `npm run build`, manual `curl` of `/api/health` directly and through the Vite proxy. |
| 2026-12-21 | 2 | Wrote the DB layer, Alembic migration, auth routes, Argon2id/JWT, admin seeding and 38 tests. Diagnosed three real defects during testing: a pooled Neon URL sharing sessions between clients, `search_path` lost on rollback, and Neon's proxy dropping startup parameters; fixed each and added a startup guard against pooled URLs. Also found stale Windows reload workers serving an old config. | Full suite run against Neon twice (38 passed both times), test schemas confirmed dropped, live signup/login/me/admin smoke test via the Vite proxy. |
| 2026-12-21 | 3 | Wrote the pure T20 scoring engine (wides, no-balls, free hits, byes/leg-byes, strike rotation, wicket credit, bowler quotas, chase/result), the fixed-rate simulator with a lease-and-fencing leader model, migration 0002 with cricket CHECK constraints, match/balls/simulate routes and tests. Chose a DB lease over the planned advisory lock after weighing half-open-connection failover. | 375 tests passed against Neon (315 engine incl. invariants over 300 full games; 23 simulator/API incl. concurrency, restart, loop, fencing, measured cadence <= 3 s). 2,000-game sanity check: mean 161 runs / 6.7 wickets per innings. Live server observed bowling every ~2.5 s. |

Developer responsibilities: review every change, run the tests, and be able to explain each design decision.
