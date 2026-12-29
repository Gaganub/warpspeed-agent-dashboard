<p align="center">
  <img src="docs/assets/banner.svg" alt="WarpSpeed Agent Dashboard — multi-agent orchestration control plane" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Gaganub/warpspeed-agent-dashboard/actions/workflows/ci.yml"><img src="https://github.com/Gaganub/warpspeed-agent-dashboard/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
  <img src="docs/assets/coverage.svg" alt="Backend test coverage">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="License: MIT"></a>
</p>

**WarpSpeed is a control plane for multi-step agent workflows.** Define a DAG of agent steps, run it with real parallelism, pause for human approval on high-risk steps, and stream every event live — then kill the server mid-run and watch it resume from checkpoint without re-executing or re-paying for finished steps.

Built for **Lightspeed India Warpspeed ’25**, then refactored three times over: crash-safe checkpointing, persistent approval gates, exactly-once SSE replay, generated API types, and a layered backend with API-key auth ([ADR-0009](docs/adr/0009-auth-ratelimit-idempotency.md)), Prometheus metrics, and an opt-in OpenTelemetry pipeline ([ADR-0010](docs/adr/0010-observability.md)). The zero-config Demo Mode from the original hackathon build still works out of the box — no backend, no API keys.

**▶ Live demo (Demo Mode, zero keys):** <https://gaganub.github.io/warpspeed-agent-dashboard/> · **⚡ Quickstart:** `cp .env.example .env && docker compose up --build` → <http://localhost:5173>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/dashboard_overview_light.png">
    <img alt="WarpSpeed dashboard in dark theme: scenario rail, KPI strip, live parallel DAG execution, and the inspector waterfall" src="docs/assets/dashboard_overview.png" width="100%">
  </picture>
</p>

<p align="center"><img src="docs/assets/demo.gif" alt="Animated Demo Mode run: parallel fan-out, a flaky step retry, the human approval gate, and completion" width="86%"></p>

---

## Capabilities

|  |  |
|---|---|
| 💥 **Crash-safe resume** — every step is checkpointed to SQLite WAL (fsync) before the run advances. Kill the process mid-gate; restart; the same gate token is still pending, and resume replays checkpoints without re-execution or re-charge. → [`backend/engine/dag_runner.py`](backend/engine/dag_runner.py) · [`state_store.py`](backend/engine/state_store.py) | 🛑 **Human-in-the-loop gates** — high-risk steps pause the run behind a persistent, single-use, expiring token bound to run+step. Forged or replayed tokens get `409`; expiry auto-rejects; every decision lands in an append-only, hash-stamped audit log. → [`ApprovalGateModal.tsx`](frontend/src/components/ApprovalGateModal.tsx) · [`backend/api/routers.py`](backend/api/routers.py) |
| ⚡ **Exactly-once streaming** — events are persisted with a per-run sequence before fan-out over SSE. Reconnect with `Last-Event-ID` and replay precisely the missed events; slow consumers get a bounded queue, then a `resync_required` marker instead of blocking producers. → [`backend/api/sse.py`](backend/api/sse.py) · [`useRunStream`](frontend/src/hooks/useRunStream.ts) | 💸 **Idempotent cost ledger** — spend commits exactly once per step, even across retries and resumes; failed attempts are ledgered separately so retries are visible but never double-billed. Rollup always equals the sum of step costs. → [`backend/engine/cost_tracker.py`](backend/engine/cost_tracker.py) · [`docs/COST_MODEL.md`](docs/COST_MODEL.md) |

Plus: a `@xyflow/react` DAG with animated edges, retry badges and gate icons; dark-first design tokens with a real light theme ([ADR-0011](docs/adr/0011-frontend-design-system-xyflow.md)); ⌘K command palette; run history with an execution heatmap; API-key roles (operator/viewer), per-client rate limiting (`429`), and persisted `Idempotency-Key` handling on run creation; `/metrics` Prometheus series with bounded labels and opt-in OTLP tracing.

---

## See it in action

Open the dashboard and Demo Mode auto-runs a Series-B diligence workflow — Research → Market ∥ Finance ∥ Technical → Risk 🔒 → IC Memo — from four built-in scenarios (diligence, support triage, incident response, vendor risk review). The `technical` step is deliberately flaky: watch attempt 2 succeed after jittered backoff. The Risk step pauses behind the approval gate:

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/trace_inspector_light.png">
    <img alt="Human-in-the-loop approval gate: token estimate, cost preview, and the full JSON payload before Approve or Reject" src="docs/assets/trace_inspector.png" width="72%">
  </picture>
</p>

The same execution as an animated timeline (regenerated from the workflow definition by [`scripts/make_dag_svg.py`](scripts/make_dag_svg.py)):

<p align="center"><img src="docs/assets/dag_execution.svg" alt="Animated DAG execution timeline for diligence-v1" width="92%"></p>

---

## Architecture

```mermaid
flowchart TB
    OP["Operator in browser"]
    subgraph FE["Dashboard SPA - React and TypeScript - frontend/"]
        UI["3-pane UI - rail, xyflow DAG, inspector<br/>hooks - useRunStream, useRunHistory, useTheme, useToasts"]
    end
    subgraph BE["FastAPI control plane - backend/"]
        API["api/routers.py - /v1 REST and SSE<br/>api/security.py - API keys, rate limit"]
        ENG["engine/dag_runner.py - Kahn levels,<br/>bounded in-level concurrency"]
        COST["engine/cost_tracker.py - commit-once ledger"]
        STORE[("engine/state_store.py<br/>SQLite WAL - checkpoints, events,<br/>gates, audit, idempotency")]
        OBS["observability.py - Prometheus /metrics<br/>JSON logs, opt-in OTel"]
    end
    OP -->|"opens dashboard"| UI
    UI -->|"POST /v1/runs, approve with token"| API
    API --> ENG
    ENG -->|"step completes"| STORE
    ENG --> COST
    STORE -->|"Last-Event-ID replay"| API
    API -->|"SSE events, exactly-once"| UI
    ENG --> OBS
```

### Failure paths (what happens when things break)

```mermaid
sequenceDiagram
    participant UI as Dashboard UI
    participant API as FastAPI /v1
    participant ENG as DAGRunner
    participant DB as SQLite WAL
    Note over ENG,DB: process killed mid-run, even mid-gate
    ENG->>DB: per-step checkpoints committed with fsync
    Note over API: restart, lifespan recovery scan
    API->>DB: startup recovery scan
    DB-->>API: pending gate becomes awaiting_approval, same token
    DB-->>API: stale running steps become interrupted, resumable
    UI->>API: POST resume for the run
    API->>ENG: replay checkpoints, no re-execution, no re-charge
    ENG->>DB: run only uncommitted steps
    Note over UI,API: SSE disconnect and reconnect
    UI->>API: GET events with Last-Event-ID 42
    API->>DB: events with seq greater than 42, exactly-once and ordered
    API-->>UI: replay, then live, heartbeat every 15s
    Note over ENG,DB: gate token forged, replayed or expired
    ENG->>DB: attempt audited with payload hash
    API-->>UI: 409 Conflict, gate stays pending, expired gates auto-reject
```

These paths are covered by tests, not just prose: kill/restart recovery is proven in the backend suite and, end-to-end through the real processes, by `e2e/recovery.spec.ts` (env-gated in CI’s compose job) — the full command map is [`docs/EVIDENCE.md`](docs/EVIDENCE.md).

---

## Measured, not claimed

Every number below is produced by a committed script; raw data is committed next to the charts.

### Parallel speedup (N=30 trials per configuration)

![Sequential vs parallel DAG execution time](docs/assets/dag_parallel_speedup.png)

*Generated by `python scripts/benchmark_dag.py` at commit `cda8613` — real `DAGRunner`, sleeping step functions, warmup discarded, medians + IQR over 30 trials. Raw trials: [`benchmarks/results.json`](benchmarks/results.json).*

| Config | Fan-out | Sequential median | Parallel median | Speedup | Amdahl ceiling |
|---|---|---|---|---|---|
| 3-step | 1 | 203.7 ms | 203.6 ms | **1.00×** | 1.00× |
| 5-step | 3 | 400.2 ms | 228.1 ms | **1.75×** | 1.77× |
| 8-step | 6 | 784.9 ms | 264.4 ms | **2.97×** | 3.00× |
| 12-step (wide) | 10 | 1466.2 ms | 404.2 ms | **3.63×** | 4.74× |

IQR ≤ 0.8 ms in every configuration. The single chain correctly shows no speedup (critical path = total work); wider fan-outs track their Amdahl ceiling. CI re-runs a reduced-trial guard (`--check`: widest median ≥ 1.5×).

### Latency under load (real HTTP API)

![Run-completion latency percentiles at 1, 10, and 50 concurrent runs](docs/assets/latency_percentiles.png)

*Generated by `python scripts/load_test.py` at commit `cda8613` — `support-triage-v1` runs via `POST /v1/runs`, create-to-completed wall time. Raw trials: [`benchmarks/load_results.json`](benchmarks/load_results.json).*

| Concurrent runs | p50 | p95 | p99 |
|---|---|---|---|
| 1 | 3,125 ms | 3,125 ms | 3,125 ms |
| 10 | 3,164 ms | 3,169 ms | 3,169 ms |
| 50 | 5,572 ms | 7,805 ms | 8,002 ms |

Flat to 10 concurrent runs; graceful degradation at 50× (thread-pool + fsync contention) — no failures, no lost checkpoints.

### Cost waterfall (one real run)

![Per-step cost waterfall for a completed diligence-v1 run](docs/assets/cost_waterfall.png)

*Generated by `python scripts/make_cost_chart.py` at commit `cda8613` from a real auto-approved API run ([summary JSON](docs/assets/demo_run_summary.json)): 6 steps, 39,300 tokens, **$0.16993 committed** — per-step bars recomputed with the same price table the backend charges from ([`docs/COST_MODEL.md`](docs/COST_MODEL.md), dated 2026-01-15), and the chart asserts bar-sum == committed total.*

---

## Quickstart

```bash
# Option A — Docker (one command)
cp .env.example .env            # safe defaults; keys optional (see below)
docker compose up --build
# Frontend → http://localhost:5173   Backend → http://localhost:8000/docs

# Option B — local dev
make dev                        # backend :8000 + frontend :5173 (Demo Mode needs no backend at all)
```

**Demo Mode needs zero configuration and zero API keys** — it runs entirely in the browser with simulated traces. The Live API adds the real FastAPI backend. Authentication is opt-in: leave `WARPSPEED_API_KEYS_OPERATOR` / `WARPSPEED_API_KEYS_VIEWER` empty for open local mode, or set them (`openssl rand -hex 32`) to enforce header/query API keys — viewer is read-only, operator can run and approve ([ADR-0009](docs/adr/0009-auth-ratelimit-idempotency.md)). Every setting is documented in [`.env.example`](.env.example).

```bash
curl -X POST localhost:8000/v1/runs -H 'Content-Type: application/json' \
  -d '{"workflow_id":"diligence-v1","auto_approve":true}'
curl localhost:8000/v1/runs/<run_id>/events                 # SSE trace
curl -H 'Last-Event-ID: 42' localhost:8000/v1/runs/<run_id>/events   # exactly-once resume
```

---

## Choices & trade-offs

| Decision | ADR | What we gain | What it costs |
|---|---|---|---|
| Topological-level parallelism, bounded in-level concurrency | [0004](docs/adr/0004-failure-semantics.md) | Wall-clock speedup bounded by the critical path; one failed branch skips only its dependents | Simultaneous token spend; exact cycle reported at validation so invalid graphs never run |
| SQLite WAL + fsync per step for checkpoints/events/gates/cost | [0001](docs/adr/0001-sqlite-wal-checkpoints.md) | Crash-safe resume with at most the in-flight step lost; zero-infra single file | A write+fsync per step; JSON-serialisable step outputs; single-process assumption |
| Persistent single-use gate tokens, TTL expiry, hash-stamped audit | [0002](docs/adr/0002-hitl-approval-tokens.md) | Gates survive restart; forged/replayed decisions rejected (`409`); accountable approvals | A human round-trip on gated steps |
| Persisted events + SSE replay (not WebSockets/polling) | [0003](docs/adr/0003-sse-last-event-id-replay.md) | Exactly-once reconnect with `Last-Event-ID`; REST-simple approvals | One-way stream; bounded queues need the `resync_required` escape hatch |
| Commit-once cost ledger; attempts tracked separately | [0005](docs/adr/0005-cost-idempotency.md) | Retries/resumes never double-bill; rollup == sum of steps, always | Static price table drifts — dated (`2026-01-15`) and documented instead |
| `/v1` API + types generated from committed OpenAPI, drift-checked in CI | [0006](docs/adr/0006-api-versioning-generated-types.md) | Frontend/backend contract can’t silently diverge | Regeneration step on contract changes (`make openapi types`) |
| Layered backend (`domain/` pure · `engine/` · `api/`), composition-only `main.py`, DI — no module-level mutable state | [0007](docs/adr/0007-layered-backend.md) | Testable without servers; settings as typed env config ([`backend/settings.py`](backend/settings.py)) | More files than a single-module app |
| Alembic schema from day one; Postgres `DATABASE_URL` accepted, live PG repository deferred | [0008](docs/adr/0008-postgres-alembic-repository.md) | Migration history starts now; SQLite verified end-to-end | PG path raises a named error until verified — not faked |
| xyflow DAG + self-hosted fonts + design tokens (CI grep gate: zero raw hex in components) | [0011](docs/adr/0011-frontend-design-system-xyflow.md) | Both themes from one component set; axe AA clean in dark **and** light | xyflow adds bundle weight (~460 KB JS / ~153 KB gzip) |

The v3 refactor was scoped by an audit of the v2 system: [`docs/AUDIT.md`](docs/AUDIT.md) (gaps M1–M11 → ADRs 0007–0011).

<details>
<summary><strong>API reference (deep dive)</strong></summary>

Canonical surface is `/v1` ([`docs/openapi.json`](docs/openapi.json), 26 paths, regenerated by `make openapi`); `/api` remains as a legacy alias. When API keys are configured: `X-API-Key` header (or `?api_key=` on SSE streams), viewer keys are read-only (`403` on mutations), per-client token bucket returns `429`, and `POST /v1/runs` honours `Idempotency-Key` (replay returns the original run, `200`).

| Endpoint | Description |
|---|---|
| `GET /v1/health` | Liveness probe |
| `GET /v1/workflows` · `/v1/workflows/{id}` | Four built-in templates: `diligence-v1`, `support-triage-v1`, `incident-response-v1`, `vendor-risk-review-v1` |
| `POST /v1/runs` | Start a run → `{run_id, levels, stream_url}` (`auto_approve` for demo) |
| `GET /v1/runs` | Run history (the left-rail feed) |
| `GET /v1/runs/{run_id}` | Summary: results, cost, checkpoints |
| `GET /v1/runs/{run_id}/events` | **SSE stream** — `Last-Event-ID` replay, heartbeat, `resync_required` |
| `GET /v1/runs/{run_id}/gates` | Gate states (pending tokens keep working across restarts) |
| `POST /v1/runs/{run_id}/approve` | Gate decision — requires the step’s single-use token |
| `POST /v1/runs/{run_id}/cancel` · `/resume` | Cancel teardown · replay-from-checkpoint resume |
| `GET /v1/runs/{run_id}/audit` | Append-only audit log (actor, decision, payload hash) |
| `GET /metrics` | Prometheus series (bounded labels) for local/CI scraping |

</details>

<details>
<summary><strong>Project structure (deep dive)</strong></summary>

```
├── frontend/                      # React + TS + Tailwind, design tokens (dark + light)
│   ├── src/design/tokens.css      # RGB-triple CSS variables — Tailwind consumes tokens only
│   ├── src/hooks/                 # useRunStream · useRunHistory · useTheme · useToasts
│   ├── src/components/            # WorkflowDAGView (xyflow) · InspectorPanel · LeftRail
│   │                              # CommandPalette · Toasts · ExecutionTraceLog · ApprovalGateModal
│   ├── src/data/demoTraces.ts     # 4 Demo-Mode scenarios (zero-config, synthetic data)
│   ├── src/api-types.ts           # GENERATED from docs/openapi.json — do not edit
│   └── e2e/                       # Playwright: demo flows, ⌘K palette, axe (both themes), recovery
├── backend/
│   ├── domain/                    # Pure models + workflow definitions (zero I/O)
│   ├── engine/                    # dag_runner · state_store (SQLite WAL) · cost_tracker · repository
│   ├── api/                       # routers · sse · security (keys/rate-limit) · deps (DI)
│   ├── settings.py                # Typed env config (documented in .env.example)
│   ├── observability.py           # JSON logs · Prometheus · opt-in OTel
│   ├── main.py                    # Composition only: create_app() factory + lifespan recovery
│   └── tests/                     # 60 tests — crash-resume, isolation, Hypothesis, SSE, gates, auth
├── benchmarks/                    # results.json (canonical raw trials) · load_results.json
├── scripts/                       # benchmark · load_test · make_*_chart · capture_demo · make_demo_gif
│                                  # make_dag_svg · make_banner · export_openapi · gen_frontend_types
├── migrations/                    # Alembic (0001_initial: 6 tables)
├── docs/
│   ├── AUDIT.md · COST_MODEL.md · EVIDENCE.md · RUNBOOK.md
│   ├── adr/0001–0011              # Every consequential decision, linked from the trade-off table
│   ├── observability/             # Grafana dashboard (compose `observability` profile)
│   └── assets/                    # banner · screenshots (both themes) · demo.gif · animated DAG SVG · charts
├── docker-compose.yml             # Hardened backend + nginx frontend (+ observability profile)
└── .github/workflows/             # ci (matrix) · pages · codeql · release · release-please
```

</details>

<details>
<summary><strong>Tests, gates &amp; observability (deep dive)</strong></summary>

```bash
make test    # pytest (coverage gate ≥90%) + Vitest — 60 backend tests, 21 frontend tests
make lint    # ruff + mypy --strict + tsc --strict + eslint + prettier + hex-gate
cd frontend && npx playwright test   # e2e: demo approve/reject, palette, axe dark+light (recovery spec is env-gated for CI compose)
make bench   # regenerate benchmark chart + raw JSON (N=30)
```

Non-negotiable CI gates: `tsc` clean, ESLint/Prettier clean, zero raw hex in `frontend/src` components (design tokens only), generated-types drift check, benchmark threshold guard, asset regeneration checks, secret scanning (gitleaks) and dependency audits. Observability: structured JSON logs with `run_id`/`step_id` correlation, Prometheus `/metrics` (run/step/cost/SSE series), and OpenTelemetry traces exported over OTLP only when `WARPSPEED_OTLP_ENDPOINT` is set — tracing can never crash boot ([ADR-0010](docs/adr/0010-observability.md)). A committed Grafana dashboard ships under `docs/observability/` behind the compose `observability` profile; ops notes live in [`docs/RUNBOOK.md`](docs/RUNBOOK.md).

Frontend specifics: self-hosted Inter + JetBrains Mono via `@fontsource` (no third-party font requests), keyboard-operable DAG (arrows move, Enter selects), ⌘K palette, toasts, skeletons, disconnect banner, and a post-restart recovery banner that offers **Resume from checkpoint** when an approval lands as `applied=stored`.

</details>

---

## Roadmap

- **Live Postgres repository** behind the existing `RunRepository` protocol (schema + migrations already committed; ADR-0008) and multi-process SSE fan-out.
- **Real provider step functions** behind the existing `StepFn` interface — the engine (concurrency, gates, cost, recovery) is provider-agnostic today.
- **Per-user identity** (OIDC) on top of the current operator/viewer API keys.
- **Release automation**: tagged releases, container images to GHCR, SBOM attestations (see `SECURITY.md`).

## ⚠️ Known limitations (honest list)

- **Simulated step functions.** Steps sleep and return canned payloads — no real LLM/provider calls. The *engine* is proven; provider integration is deliberately out of scope.
- **Single-process backend.** SQLite WAL + in-process SSE fan-out assume one host. The Postgres driver option is wired in settings but the live PG repository is deferred per ADR-0008 (the factory raises a named `NotImplementedError` rather than pretending).
- **Shared API keys, not user identity.** Operator/viewer keys are capabilities for a deployment, not accounts; gate tokens are per-run capabilities. Put the API behind your gateway for real deployments.
- **Static price table.** Dated 2026-01-15 in [`docs/COST_MODEL.md`](docs/COST_MODEL.md); update `PRICES_AS_OF` when prices move.
- **Static Pages demo is Demo-Mode only** (no backend by design) — use `docker compose up` for the Live API.
- **Dependency advisories at scan time** are tracked in [`docs/EVIDENCE.md`](docs/EVIDENCE.md) (a no-fix-yet transitive Pillow CVE used only by benchmark/GIF tooling; npm findings confined to dev tooling).

## Attribution & history

Originally built for **Lightspeed India Warpspeed ’25** as a v1 demo: a visual DAG dashboard over simulated traces. Since then it has been refactored into a control-plane-grade system — crash-safe checkpointing, persistent single-use HITL gates with audit, exactly-once SSE, idempotent cost accounting, generated types, property-based tests, key-based auth with rate limiting, metrics/tracing, and a design-token frontend with both themes — while preserving the zero-key Demo Mode and the Warpspeed ’25 identity.

MIT licensed — see [`LICENSE`](LICENSE). See [`SECURITY.md`](SECURITY.md) for reporting, [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) for community rules, and [`CONTRIBUTING.md`](CONTRIBUTING.md) to contribute.
