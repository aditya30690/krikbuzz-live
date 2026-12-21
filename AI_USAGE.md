# AI Usage Log

AI development tools are permitted in this competition. This log records what AI generated and how it was verified. It is updated every phase.

Tool: Claude Code (Anthropic, model Claude Opus 5.5), used in VS Code.

| Date | Phase | What the AI did | How it was verified |
|---|---|---|---|
| 2026-12-21 | 0 | Drafted the requirements analysis, architecture, data model, test strategy, hosting and risk plan. Developer reviewed it and changed: zero-based overs, managed cloud services before local installs, AI commentary required for every ball, grounding on structured facts, every ball to reach every client within 1 s. | Plan reviewed and corrected by the developer before any code was written. |
| 2026-12-21 | 1 | Scaffolded the monorepo (Vite React TS template, FastAPI app, settings, health endpoint, contract tests, Dockerfiles, Caddyfile, compose file, CI, docs). Extracted 2 contact-sheet frames from the developer's reference video with ffmpeg to study typography and transitions (frames deleted, video git-ignored). | `pytest` (3 passed), `ruff check`, `oxlint`, `npm run build`, manual `curl` of `/api/health` directly and through the Vite proxy. |

Developer responsibilities: review every change, run the tests, and be able to explain each design decision.
