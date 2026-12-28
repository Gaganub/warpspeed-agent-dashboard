# Changelog

All notable changes to this project are documented here (Keep a Changelog format).

## [Unreleased]

## [2.0.0] — Control-plane hardening

### Added
- SQLite (WAL) checkpoint store: runs, checkpoints, approval gates, SSE event
  log and append-only audit log survive process death (ADR-0001/0002).
- Per-gate single-use approval tokens with expiry → auto-reject; decisions
  audit-logged with token/payload hashes; gates survive backend restart.
- Per-step timeouts, full-jitter seeded retries, whole-run cancellation
  endpoint (`cancelled` ≠ `failed`), resume endpoint.
- SSE with persisted monotonic event log: `Last-Event-ID` exactly-once
  replay, heartbeats, bounded slow-consumer queues with `resync_required`.
- API v1 (`/v1`) with history/audit/gates endpoints; OpenAPI exported to
  `docs/openapi.json`; frontend types generated from it (CI drift check).
- Structured JSON logs with run/step correlation.
- Tests: 39 backend (Hypothesis properties, 20-run isolation, subprocess
  crash-kill resume, real-uvicorn SSE reconnect) + 11 Vitest + 3 Playwright
  e2e (incl. axe). Coverage gate ≥90% (95% at release).
- Benchmark: N=30 median/IQR across 3/5/8/12-step fan-outs, Amdahl
  ceiling overlay, committed raw results JSON + CI threshold guard.
- CI: ruff, mypy strict, coverage gate, tsc/eslint/prettier, vitest,
  compose-stack e2e, screenshot drift check, benchmark guard, gitleaks,
  pip-audit/npm-audit, link check. Dependabot for pip/npm/actions/docker.
- GitHub Pages live demo (static Demo Mode) on merge to main.
- Hardened containers (non-root, multi-stage nginx frontend, healthchecks),
  LICENSE (MIT), .env.example, Makefile, pre-commit, COST_MODEL.md.

### Changed
- Failure semantics made explicit: continue-independent-branches
  (ADR-0004); run status gains `cancelled`; cost accounting split into
  idempotent committed ledger + attempt ledger (ADR-0005).

## [1.0.0] — Warpspeed '25 hackathon build
- FastAPI DAG runner + SSE, React dark-mode dashboard with Demo Mode,
  single-trial benchmark chart, Playwright screenshots, basic CI.
