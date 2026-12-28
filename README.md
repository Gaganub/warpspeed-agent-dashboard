# ⚡ WarpSpeed Agent Dashboard

**A control-plane-grade multi-step agent orchestration dashboard — inspect a full agent run visually in 10 seconds, kill the server mid-run, and watch it resume without re-paying for completed steps.**

![WarpSpeed Agent Dashboard — dark-mode hero](docs/assets/dashboard_overview.png)

Built for **Lightspeed India Warpspeed '25** · FastAPI DAG orchestration engine + React/TypeScript/Tailwind telemetry UI · **Demo Mode works out-of-the-box with zero API keys.**

[![CI](https://github.com/Gaganub/warpspeed-agent-dashboard/actions/workflows/ci.yml/badge.svg)](https://github.com/Gaganub/warpspeed-agent-dashboard/actions/workflows/ci.yml)
![Backend coverage](docs/assets/coverage.svg)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**▶ Live zero-key demo:** <https://gaganub.github.io/warpspeed-agent-dashboard/> (static Demo Mode build, deployed by `.github/workflows/pages.yml` on merge to `main`)

**📋 Evidence map:** every claim below maps to a command + output in [`docs/EVIDENCE.md`](docs/EVIDENCE.md)

---

## 👀 See it in action

![Demo Mode run: parallel fan-out, flaky retry, approval gate, completion](docs/assets/demo.gif)

| Live DAG + KPI strip (above) | Human-in-the-loop gate |
|---|---|
| KPI strip (success rate, latency, cost/run), topological DAG with parallel fan-out, live trace table | Run **pauses** at the high-risk Risk Agent step until an operator approves — exact tokens, cost and JSON payload shown |

![Approval gate](docs/assets/trace_inspector.png)

**Try it:** open the dashboard → Demo Mode auto-runs a realistic Series-B deep-tech diligence workflow (Research → Market ∥ Finance ∥ Technical → Risk 🔒 → IC Memo). The `technical` step is deliberately flaky — watch attempt 2 succeed after jittered backoff. Click any DAG node or trace row to inspect its structured payload. Toggle **Live API** to stream real runs from the FastAPI backend over SSE.

---

## 🏗️ Architecture

```mermaid
flowchart LR
    subgraph BE["FastAPI backend (backend/)"]
        Sched["DAG Scheduler<br/>dag_runner.py<br/>topological levels"] --> Workers["Parallel step workers<br/>asyncio.gather per level"]
        Workers -->|step result| Store[("SQLite WAL StateStore<br/>state_store.py<br/>checkpoints + events + audit")]
        Workers --> Cost["Cost Tracker<br/>cost_tracker.py<br/>idempotent commit"]
        Sched -->|approval_required| Gate{"Human-in-the-Loop<br/>Gate 🔒<br/>single-use token"}
        Gate -->|approve / reject| Sched
        Store -->|Last-Event-ID replay| SSE["SSE fan-out<br/>main.py<br/>bounded queues + heartbeat"]
    end
    subgraph FE["React telemetry UI (frontend/)"]
        DAG["WorkflowDAGView"]
       ověTrace["ExecutionTraceLog"]
        KPI["AgentMetricsBar"]
        Modal["ApprovalGateModal"]
    end
    BE -->|"REST /v1 create run"| FE
    BE -->|"SSE live trace"| FE
    FE -->|"POST /v1/.../approve (token)"| BE
```

**Flow:** Scheduler executes the DAG level-by-level → steps in a level run concurrently → every terminal step is checkpointed (SQLite WAL, `synchronous=FULL`) and cost-committed exactly once → events are persisted, then streamed over SSE with replay → gated steps pause until a human decides with a single-use, expiring token.

### Failure paths (what happens when things break)

```mermaid
sequenceDiagram
    participant UI as Dashboard UI
    participant API as FastAPI (/v1)
    participant ENG as DAGRunner
    participant DB as SQLite WAL
    participant AUD as Audit log

    Note over ENG,DB: process killed mid-run
    ENG->>DB: per-step checkpoints committed (fsync)
    Note over API: restart
    API->>DB: startup recovery scan
    DB-->>API: pending gate → awaiting_approval (same token)
    DB-->>API: stale running → interrupted (resumable)
    UI->>API: POST /v1/runs/{id}/resume
    API->>ENG: replay checkpoints (no re-execution, no re-charge)
    ENG->>DB: re-run only uncommitted steps
    Note over UI,API: SSE disconnect / reconnect
    UI->>API: GET /events  Last-Event-ID: 42
    API->>DB: events with seq > 42 (exactly-once, ordered)
    API-->>UI: replay … then live (heartbeat every 15s)
    Note over UI,API: slow consumer
    API-->>UI: queue overflow → resync_required marker → replay from log
    Note over ENG,AUD: gate token forged / replayed / expired
    ENG->>AUD: gate_decision recorded with payload hash
    API-->>UI: 409 Conflict — gate stays pending (approve) or step auto-rejects on expiry
```

---

## 🚀 Quickstart

### Option A — Docker (one command)

```bash
cp .env.example .env        # sensible defaults; override as needed
docker compose up --build
# Frontend → http://localhost:5173   Backend → http://localhost:8000/docs
```

### Option B — Local dev

```bash
# Backend (terminal 1)
pip install -r backend/requirements.txt
uvicorn backend.main:app --port 8000

# Frontend (terminal 2)
cd frontend && npm install && npm run dev
# → http://localhost:5173 — Demo Mode needs no backend or API keys
```

### Regenerate every visual (all generators committed)

```bash
python scripts/benchmark_dag.py     # → docs/assets/dag_parallel_speedup.png (300 DPI) + raw JSON
python scripts/capture_demo.py      # → dashboard_overview.png + trace_inspector.png (1440×900, Playwright)
python scripts/make_demo_gif.py     # → docs/assets/demo.gif (Playwright frames + Pillow)
make badge                          # → docs/assets/coverage.svg
```

---

## 📊 Benchmark — why parallel DAGs?

![Sequential vs parallel DAG execution](docs/assets/dag_parallel_speedup.png)

Real measurements from `scripts/benchmark_dag.py` (actual `DAGRunner`, sleeping step functions, **N=30 trials/config**, warmup discarded, medians + IQR; raw trials in [`docs/assets/dag_benchmark_results.json`](docs/assets/dag_benchmark_results.json)):

| Config | Fan-out | Sequential median | Parallel median | Speedup | Amdahl ceiling |
|---|---|---|---|---|---|
| 3-step | 1 | 204.2 ms | 204.3 ms | **1.00×** | 1.00× |
| 5-step | 3 | 400.3 ms | 228.2 ms | **1.75×** | 1.77× |
| 8-step | 6 | 785.4 ms | 265.1 ms | **2.96×** | 3.00× |
| 12-step (wide) | 10 | 1466.7 ms | 404.6 ms | **3.63×** | 4.74× |

IQR ≤ 1.2 ms in every configuration. The single-chain config correctly shows no speedup (critical path = total work); wider fan-outs approach their Amdahl ceiling. CI re-runs a reduced-trial guard (`--check`, widest median ≥ 1.5×) on every push.

---

## 🧭 Choices & Trade-offs

Decisions are recorded as ADRs in [`docs/adr/`](docs/adr/); the Phase 0 audit that motivated the v2 refactor is [`docs/AUDIT.md`](docs/AUDIT.md).

### 1. DAG parallelism — topological levels, bounded in-level concurrency
Steps are grouped into topological levels (Kahn's algorithm). Every step in a level whose dependencies completed runs **concurrently** (`asyncio.gather`); the next level starts only when the level drains. Cycle detection reports the **exact** cycle at validation time, so an invalid graph never executes a step. *Trade-off:* concurrency costs simultaneous tokens/cost and harder per-step debugging, to buy wall-clock speedup bounded by the **critical path**. One branch failing skips only its dependents (ADR-0004 failure semantics).

### 2. Crash-safe checkpointing — SQLite WAL, fsync per step
Every terminal step result, SSE event, gate and cost row is committed to SQLite (WAL + `synchronous=FULL`) before the run moves on. `resume()` replays completed checkpoints **without re-executing or re-charging** them; a killed process loses at most the in-flight step. Proven by a simulated process-death test (`test_kill_resume_reruns_only_uncommitted`) and a real-server restart test. *Trade-off:* a write + fsync per step, and step outputs must be JSON-serialisable.

### 3. Human-in-the-loop gates — persistent, single-use tokens, expiring, audited
`requires_approval` steps **pause the run** (persistently — the gate survives restart with the same token). Decisions must present the step's single-use token bound to run+step; forged/replayed tokens get `409` and the gate stays pending. Gates carry a per-step TTL (`approval_expiry_s`; `None` = no expiry) — an expired gate auto-rejects and is audited. Every decision is appended to an audit log recording the payload hash, surfaced in the UI. Reject ⇒ step rejected, downstream `skipped`. *Trade-off:* a human round-trip on gated steps vs. unattended high-blast-radius execution.

### 4. SSE with persisted replay (not WebSockets/polling)
Events are persisted with a monotonic per-run sequence before fan-out. Reconnecting clients send `Last-Event-ID` and replay exactly the missed events — no duplicates, no gaps (proven against a real uvicorn server). Heartbeats keep proxies awake; slow consumers get a bounded queue, then a `resync_required` marker instead of blocking the producer. *Trade-off:* one-way stream, so approvals are plain POSTs — deliberately REST-simple and auditable.

### 5. Cost accounting — commit once, ledger attempts separately
`CostTracker.record()` commits exactly once per step (idempotent under retries/resume); failed attempts are tracked in a separate ledger so retries are visible but never double-charged. Prices are a dated static table ([`docs/COST_MODEL.md`](docs/COST_MODEL.md), `PRICES_AS_OF="2026-01-15"`). *Trade-off:* a static price table drifts from real provider pricing — dated and documented rather than silently wrong.

### 6. Demo Mode first, API-ready
The frontend ships realistic simulated traces with **zero configuration** (that's what GitHub Pages serves), and the Live API toggle swaps in real FastAPI SSE runs through the same typed event contract — frontend types are **generated** from the committed OpenAPI spec with a CI drift check (ADR-0006). *Trade-off:* two execution paths to maintain, mitigated by one shared event model and the drift gate.

---

## 🔌 API (FastAPI, `/v1` canonical — `/api` kept as legacy alias)

| Endpoint | Description |
|---|---|
| `GET /v1/health` | Liveness probe |
| `GET /v1/workflows` | Workflow templates (diligence demo, support triage) |
| `POST /v1/runs` | Start a run → `{run_id, levels, stream_url}` (`auto_approve` for demo) |
| `GET /v1/runs` | Run history |
| `GET /v1/runs/{run_id}/events` | **SSE stream** (`Last-Event-ID` replay, heartbeat, `resync_required`) |
| `POST /v1/runs/{run_id}/approve` | Decide a gate — requires the step's single-use token |
| `POST /v1/runs/{run_id}/cancel` · `/resume` | Cancel teardown / replay-from-checkpoint resume |
| `GET /v1/runs/{run_id}/audit` · `/gates` | Append-only audit log (payload hashes) · gate states |
| `GET /v1/runs/{run_id}` | Final summary: results, cost, checkpoints |

```bash
curl -X POST localhost:8000/v1/runs -H 'Content-Type: application/json' \
  -d '{"workflow_id":"diligence-v1","auto_approve":true}'
curl localhost:8000/v1/runs/<run_id>/events   # SSE trace
curl -H 'Last-Event-ID: 42' localhost:8000/v1/runs/<run_id>/events   # exactly-once resume
```

Full contract: [`docs/openapi.json`](docs/openapi.json) (23 paths, regenerated by `make openapi`, drift-checked in CI). No API keys anywhere — model pricing is a static public table in `cost_tracker.py`.

---

## 🗂️ Project structure

```
├── frontend/                      # React + TypeScript + Tailwind (dark-mode telemetry UI)
│   ├── src/components/            # WorkflowDAGView · ExecutionTraceLog · AgentMetricsBar · ApprovalGateModal
│   ├── src/data/demoTraces.ts     # Realistic Demo Mode (works w/o API keys)
│   ├── src/api-types.ts           # GENERATED from docs/openapi.json — do not edit
│   └── e2e/                       # Playwright: demo flow, gate reject, axe a11y
├── backend/
│   ├── engine/                    # dag_runner.py · state_store.py (SQLite WAL) · cost_tracker.py
│   ├── main.py                    # REST + SSE API (/v1), startup recovery, JSON logs
│   └── tests/                     # engine, isolation + Hypothesis properties, API/SSE, coverage edges
├── scripts/                       # benchmark_dag.py · capture_demo.py · make_demo_gif.py · export_openapi.py · gen_frontend_types.py
├── docs/
│   ├── AUDIT.md · COST_MODEL.md · EVIDENCE.md
│   ├── adr/0001–0006              # SQLite WAL · HITL tokens/audit · SSE replay · failure semantics · cost idempotency · /v1 + generated types
│   ├── openapi.json               # committed API contract
│   └── assets/                    # screenshots · demo.gif · benchmark chart + raw JSON · coverage.svg
├── docker-compose.yml             # hardened backend (non-root, healthcheck) + frontend (nginx, SSE proxy)
└── .github/workflows/             # ci.yml (7 jobs) · pages.yml (live demo)
```

## ✅ Tests & CI

```bash
python -m pytest backend/tests -q          # 49 tests — engine, crash-resume, 20-run isolation,
                                           # Hypothesis properties, SSE exactly-once (real server), gates/audit
cd frontend && npm test                    # 11 Vitest/RTL component tests
cd frontend && npx playwright test         # 3 e2e tests (gate approve/reject paths) + axe clean
make lint                                  # ruff + mypy --strict + eslint + prettier
```

Backend coverage: **95%** (gate ≥90% in CI). GitHub Actions (`.github/workflows/ci.yml`) runs 7 jobs on every push/PR: backend lint/types/tests/coverage, frontend lint/types/tests/build, Playwright e2e against the compose stack, screenshot-drift, benchmark guard, secret/dependency security scans, and link checks.

---

## ⚠️ Known limitations (honest list)

- **Simulated step functions.** Steps sleep and return canned payloads — no real LLM/provider calls. The *engine* (concurrency, crash/reconnect, gates, cost) is proven; provider integration is deliberately out of scope.
- **Single-process backend.** SQLite WAL + in-process SSE fan-out assume one host/process. Horizontal scaling would need a shared event log and cross-process fan-out.
- **No user authentication.** Gate tokens are per-run capabilities, not identity. Put the API behind your gateway/auth before real deployment.
- **Dependency advisories at scan time.** `pip-audit`: 1 transitive Pillow CVE (`CVE-2026-137940`, no fix version published yet; Pillow is benchmark/GIF-only — the runtime image excludes it). `npm audit`: 14 findings, all in dev tooling (vitest/vite/eslint trees), fixes require major bumps tracked by Dependabot. CI uploads both reports as artifacts; see [`docs/EVIDENCE.md`](docs/EVIDENCE.md).
- **Static Pages demo is Demo-Mode only** (no backend by design) — use `docker compose up` for the Live API.
- **Docker was not exercised in the authoring sandbox** (no container runtime available there); the CI e2e job builds and boots the compose stack on every push.

---

## 🙏 Attribution & history

Originally built for **Lightspeed India Warpspeed '25** as a v1 demo: a visual DAG dashboard with simulated traces. Since then it was refactored into a control-plane-grade system — crash-safe SQLite checkpointing, persistent single-use HITL gate tokens with an audit log, persisted-event SSE with exactly-once reconnect, idempotent cost accounting, generated API types, property-based tests, and a 7-job CI pipeline — while keeping the zero-key Demo Mode and the original Warpspeed ’25 identity intact.

*Positioning: my Lightspeed insider hook — built for **Lightspeed India Warpspeed '25**, refactored into a crisp, demonstrable multi-step agent execution control plane that any partner can inspect visually in 10 seconds.*

MIT licensed — see [`LICENSE`](LICENSE). Contributions: [`CONTRIBUTING.md`](CONTRIBUTING.md) · [`CHANGELOG.md`](CHANGELOG.md) · [`Makefile`](Makefile) (`make dev|test|lint|bench|shots`).
