# Phase 0 Audit — v1 ("hackathon-complete") vs control-plane-grade

Audited at commit `010cdd7` before any refactor. Baseline commands run first:

```
python3 -m pytest backend/tests/ -q   → 9 passed in 0.44s
cd frontend && npm run typecheck      → tsc --noEmit, clean
benchmark (v1)                         → 3-step 1.00× · 5-step 1.67× · 8-step 2.80× (single trial each)
```

## Ranked gaps (severity × likelihood a Lightspeed partner hits it in diligence)

### P0 — correctness under crash / concurrency / hostile input

| # | Gap | Evidence (v1 file:line) | Fix (phase) |
|---|---|---|---|
| G1 | **Checkpointing is not crash-safe.** Whole-store JSON rewritten with `write_text` on every save (non-atomic, no fsync); a crash mid-write corrupts the file; `_load` then **silently swallows** the corruption (`except: pass`) and the run "resumes" from nothing. | `state_store.py:88-103` (`_flush_locked` L94, `_load` L96-103) | SQLite WAL + `synchronous=FULL`, one transaction per checkpoint (P1, ADR-0001) |
| G2 | **No run/step isolation guarantee in `CostTracker`:** `_steps` is a bare list mutated from worker threads with no lock and no idempotency — a resumed/replayed step can double-bill; failed attempts bill $0 (dishonest). | `cost_tracker.py:49-65` | Lock + idempotent per-step commit + attempt ledger (P1/P5, ADR-0005) |
| G3 | **Approval gate is a shared mutable flag.** One `asyncio.Event` + `_approved` for *all* gates: approving gate A releases gate B; no token, no single-use, no expiry, no audit. Anyone who can reach the API can approve anything, forever, repeatedly. | `dag_runner.py:126,175-182,249-251`; `main.py:222-233` (tokenless `approve`) | Per-gate single-use token bound to run+step, persisted, expiry→auto-reject, append-only audit log (P2, ADR-0002) |
| G4 | **No cancellation, no per-step timeout.** A hung tool call hangs the level forever; cancelling the driving task leaves `ThreadPoolExecutor` workers orphaned (`as_completed` at L269 has no teardown path). Run states only `completed`/`failed`. | `dag_runner.py:184-216,262-272` | `timeout_s` per step via `asyncio.wait_for`, `POST /v1/runs/{id}/cancel`, `CANCELLED` state (P1, ADR-0004) |
| G5 | **SSE cannot resume.** Events live only in an in-memory `queue.Queue`; a disconnect loses everything not yet read; no event IDs, no `Last-Event-ID`, no heartbeat (proxies idle-timeout), unbounded queue = slow-consumer OOM. No teardown accounting. | `main.py:140,187-220` | Persisted monotonic event log + `Last-Event-ID` replay, heartbeat, bounded subscriber queues + `resync_required`, finally-teardown (P3, ADR-0003) |
| G6 | **Cycle error doesn't name the cycle.** Kahn remainder ≠ a cycle; message lists leftover nodes, useless for debugging a 40-step graph. | `dag_runner.py:154-156` | DFS cycle extraction, error contains `a -> b -> … -> a` (P1) |
| G7 | **`_runs` is process-local memory.** Backend restart loses every run and every paused gate — the exact "resume after restart" story the README claims is false across processes. | `main.py:93` | Runs/gates/events/audit persisted in SQLite; startup recovery scan; `/v1/runs` history (P2/P3) |
| G8 | **Results dict mutated from worker threads** (`self.results[node.id] = …` inside `_execute_step_sync`) while the event loop reads it — race under free-threaded/future Python, untestable determinism. | `dag_runner.py:201,214` | Workers return values; only the event loop mutates run state (P1) |

### P1 — untested, unverifiable claims

| # | Gap | Evidence |
|---|---|---|
| G9 | Only `dag_runner` has tests (9 tests, 1 file). `state_store`, `cost_tracker`, SSE, approval endpoints: **zero coverage**. Frontend: **zero tests**. | `backend/tests/` (1 file); no `*.test.*` in `frontend/` |
| G10 | Retry backoff is fixed `delay × 2^(n-1)` with real `time.sleep` — no jitter (thundering herd on shared tools), untestable without waiting. | `dag_runner.py:209` |
| G11 | Benchmark is **single-trial**: one number per configuration, no variance, no critical-path bound; chart values change run-to-run. README quotes them as facts. | `scripts/benchmark_dag.py` (v1) |
| G12 | `lint` script is literally `tsc --noEmit` — no ESLint, no Prettier, no ruff/mypy anywhere. CI (1.2 KB) = pytest + tsc + build only: no coverage gate, no e2e, no security scan, no link check. | `frontend/package.json` scripts; `.github/workflows/ci.yml` |
| G13 | `types.ts` is hand-maintained against the API — drift is silent. | `frontend/src/types.ts` |
| G14 | No LICENSE, `.env.example`, Makefile, CHANGELOG, CONTRIBUTING, pre-commit, Dependabot. | repo root listing |

### P2 — frontend depth / a11y

| # | Gap | Evidence |
|---|---|---|
| G15 | No error boundary, no disconnected banner (SSE `onerror` only sets a transient notice), no skeleton/empty states; DAG nodes are mouse-only (`<g onClick>`, no focus/keyboard); modal has no focus management or expiry handling. | `App.tsx`, `WorkflowDAGView.tsx:98-115`, `ApprovalGateModal.tsx` |
| G16 | Demo Mode only exercises happy paths (+ gate). A reviewer never sees retry/failure handling in 10 seconds. | `App.tsx` demo engine, `demoTraces.ts` |
| G17 | Metrics bar blends projected vs accrued tokens (`AgentMetricsBar` counts pending steps' tokens) — KPI can show 28,684 tokens mid-run before those steps execute. | `AgentMetricsBar.tsx` token reduction |

### P3 — ship-ability

| # | Gap | Evidence |
|---|---|---|
| G18 | Frontend container runs the **Vite dev server** as root; backend runs as root; base images unpinned; no multi-stage build. | `frontend/Dockerfile`, `backend/Dockerfile` |
| G19 | Screenshots/benchmark can silently go stale — nothing regenerates or diffs them in CI. | `ci.yml` |
| G20 | CORS `allow_origins=["*"]` (acceptable for loopback demo, must be env-driven + documented). | `main.py:43` |

## Decisions taken from this audit

ADRs in `docs/adr/`: 0001 SQLite-WAL checkpointing · 0002 HITL tokens + audit ·
0003 SSE replay (`Last-Event-ID`) · 0004 failure semantics (continue-independent)
+ `asyncio.gather` over `TaskGroup` · 0005 cost idempotency · 0006 API versioning +
generated types. Each Phase below maps to gap IDs above; `docs/EVIDENCE.md`
records the before/after proof per gap.

---

## 2026 enterprise makeover audit (Phase 0, second pass)

Baseline after the control-plane refactor (commits `1a7b604`..`7de332c`), verified by
running the suites before any makeover code was written:

```
$ python -m pytest backend/tests
49 passed, 1 warning in 6.33s
$ grep -rnE "#[0-9a-fA-F]{6}" frontend/src --include="*.tsx" | grep -v ".test." | wc -l
22        # ad-hoc hex colors in components — no design tokens exist
$ wc -l frontend/src/App.tsx backend/main.py
  729 frontend/src/App.tsx      # monolith: demo engine + live SSE + layout in one file
  488 backend/main.py           # monolith: settings-from-env scattered, routes, SSE, logging
```

Ranked gaps against the enterprise-makeover mission (correctness/security first):

| # | Gap | Evidence |
|---|---|---|
| M1 | **No authentication or authorization.** Anyone who can reach the API can create runs, approve gates (token is broadcast over SSE), and cancel runs. CORS defaults to `*`. | `backend/main.py` (no auth dependency anywhere) |
| M2 | **No rate limiting, no idempotency keys** on run creation — a retried POST creates a duplicate paid run. | `POST /v1/runs` handler |
| M3 | **No metrics/traces.** Observability stops at JSON logs; no `/metrics`, no OpenTelemetry, despite cost/latency being core KPIs. | `backend/main.py` |
| M4 | **Monoliths**: `main.py` mixes settings, logging, workflows, schemas, SSE fan-out and routes; `App.tsx` mixes demo simulation engine, live SSE handling and layout. No domain/api/settings layering, module-level env reads. | file sizes above |
| M5 | **Schema owned by `CREATE TABLE IF NOT EXISTS` in code** — no migrations tool (Alembic), no Postgres option, no repository abstraction. | `backend/engine/state_store.py:24+` |
| M6 | **Frontend has no design system**: 22 hard-coded hex values in components, no tokens, no light theme, Tailwind palette classes used ad hoc. Custom SVG DAG (no animated edges, no zoom/pan) instead of a scene-graph renderer. | `WorkflowDAGView.tsx:21-34` |
| M7 | **Layout is a single column**: no run-history rail, no heatmap, no inspector tabs (waterfall/payload/cost), no command palette, no toasts, no skeletons. `App.tsx` at 729 lines blocks reuse/testing of stream logic (no hooks, no hook tests). | `App.tsx` |
| M8 | **Demo Mode covers 2 scenarios** (diligence, support triage) and only the happy path + one flaky retry; no rejection or gate-expiry story, no incident/vendor scenarios. | `demoTraces.ts` (2 workflows) |
| M9 | **Measurement suite incomplete**: benchmark exists (N=30 + JSON), but no cost waterfall, no load/latency-percentile chart, no animated DAG SVG, screenshots dark-theme only, no `benchmarks/results.json` at the conventional path. | `scripts/`, `docs/assets/` |
| M10 | **Ops gaps**: CI is single-version (no Python 3.11/3.12 × Node 20/22 matrix), no CodeQL, no SBOM, no release-please/GHCR pipeline, no compose `observability` profile, containers not read-only-rootfs, no SECURITY.md/CODE_OF_CONDUCT/templates/CODEOWNERS/RUNBOOK. | `.github/`, `docker-compose.yml` |
| M11 | **README v2 is solid but not flagship-grade**: no self-hosted hero banner, no theme-adaptive hero `<picture>`, no capability cards, no animated DAG asset, trade-offs not linked per-row to ADRs, no `<details>` depth sections, no roadmap. | `README.md` |

Decisions for M1–M11 are recorded in ADR-0007…0012. Implementation phases map to the
makeover mission's Phase 1 (backend layers/auth/observability), Phase 2 (design system +
xyflow UI), Phase 3 (measurement suite), Phase 4 (README), Phase 5 (ops/supply chain);
`docs/EVIDENCE.md` gains a matching makeover section with before/after proof.
