# ⚡ WarpSpeed Agent Dashboard

**A demonstrable multi-step agent execution control plane — inspect a full agent run visually in 10 seconds.**

![WarpSpeed Agent Dashboard — dark-mode hero](docs/assets/dashboard_overview.png)

Built for **Lightspeed India Warpspeed '25** · FastAPI DAG orchestration engine + React/TypeScript/Tailwind telemetry UI · **Demo Mode works out-of-the-box with zero API keys.**

[![CI](https://github.com/Gaganub/warpspeed-agent-dashboard/actions/workflows/ci.yml/badge.svg)](https://github.com/Gaganub/warpspeed-agent-dashboard/actions/workflows/ci.yml)

---

## 👀 See it in action

| Live DAG + KPI strip (above) | Human-in-the-loop gate |
|---|---|
| KPI strip (success rate, latency, cost/run), topological DAG with parallel fan-out, live trace table | Run **pauses** at the high-risk Risk Agent step until an operator approves — exact tokens, cost and JSON payload shown |

![Approval gate](docs/assets/trace_inspector.png)

**Try it:** open the dashboard → Demo Mode auto-runs a realistic Series-B deep-tech diligence workflow (Research → Market ∥ Finance ∥ Technical → Risk 🔒 → IC Memo). Click any DAG node or trace row to inspect its structured payload. Toggle **Live API** to stream real runs from the FastAPI backend over SSE.

---

## 🏗️ Architecture

```mermaid
flowchart LR
    subgraph BE["FastAPI backend (backend/)"]
        Sched["DAG Scheduler<br/>dag_runner.py<br/>topological levels"] --> Workers["Parallel Tool Workers<br/>ThreadPoolExecutor"]
        Workers -->|step result| Store[("Checkpoint Store<br/>state_store.py<br/>resume / replay")]
        Workers --> Cost["Cost Tracker<br/>cost_tracker.py<br/>tokens + USD"]
        Sched -->|approval_required| Gate{"Human-in-the-Loop<br/>Gate 🔒"}
        Gate -->|approve / reject| Sched
    end
    subgraph FE["React telemetry UI (frontend/)"]
        DAG["WorkflowDAGView"]
        Trace["ExecutionTraceLog"]
        KPI["AgentMetricsBar"]
        Modal["ApprovalGateModal"]
    end
    BE -->|REST create run| FE
    BE -->|"SSE live trace"| FE
    FE -->|POST /approve| BE
```

**Flow:** Scheduler executes the DAG level-by-level → independent steps run in parallel workers → every terminal step is checkpointed + costed → events stream to the UI over SSE → gated steps pause until a human approves.

---

## 🚀 Quickstart

### Option A — Docker (one command)

```bash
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

### Regenerate the visuals

```bash
python scripts/benchmark_dag.py     # → docs/assets/dag_parallel_speedup.png (300 DPI)
python scripts/capture_demo.py      # → dashboard_overview.png + trace_inspector.png (1440×900, Playwright)
```

---

## 📊 Benchmark — why parallel DAGs?

![Sequential vs parallel DAG execution](docs/assets/dag_parallel_speedup.png)

Real measurements from `scripts/benchmark_dag.py` (actual `DAGRunner`, sleeping step functions): **1.67× on a 5-step workflow, 2.80× on an 8-step workflow** — the fan-out level collapses to its slowest branch instead of summing every step.

---

## 🧭 Choices & Trade-offs

### 1. DAG parallelism — topological levels + thread pool
Steps are grouped into topological levels (Kahn's algorithm). Every step in a level whose dependencies completed runs **concurrently** in a `ThreadPoolExecutor`; the next level starts only when the level drains. *Trade-off:* we pay for concurrency (more simultaneous tokens/cost, harder per-step debugging) to buy wall-clock speedup bounded by the **critical path**, not the sum of steps. Cycle detection runs at validation time, so an invalid graph never executes a single step. Independent branches are isolated — one branch failing doesn't kill siblings, only its dependents (skipped).

### 2. Checkpointing & resume — every step persisted
Each terminal step result (output, tokens, latency, attempts) is written to the `StateStore`. `resume()` replays completed checkpoints **without re-executing** them and re-runs only from the failure point. *Trade-off:* storage + serialization cost per step, and outputs must be JSON-serialisable — in exchange, a crashed 40-step run doesn't repay 39 steps of tokens to recover, and replays are deterministic from the checkpoint log. Bounded retries (initial + `max_retries`, exponential backoff) sit *inside* a step so transient tool failures heal without restarting the run.

### 3. Human-in-the-loop safety gates
Nodes flagged `requires_approval` **pause the run** and emit an `approval_required` SSE event; execution resumes only on operator approve/reject (reject ⇒ step rejected, downstream safely skipped). *Trade-off:* a human round-trip of latency on gated steps vs. preventing an unattended agent from executing high-blast-radius actions (external sends, financial commitments). The gate surfaces exact est. tokens/cost + payload before approval, so the human decides with numbers, not vibes. Demo Mode exposes the same gate interactively; the API supports an explicit `auto_approve` policy for trusted/demo runs.

### 4. SSE for the live trace (not WebSockets/polling)
Step events are sparse, server→client only, and must survive proxies — Server-Sent Events fit perfectly: simple `EventSource`, auto-reconnect semantics, no handshake overhead. *Trade-off:* SSE is one-way, so approvals go over a plain POST — which is arguably a feature (the control plane stays REST-simple and auditable).

### 5. Demo Mode first, API-ready
The frontend ships realistic simulated traces with **zero configuration**, and the Live API toggle swaps in real FastAPI SSE runs through the same event contract (`step_started`, `approval_required`, …). *Trade-off:* two execution paths to maintain — mitigated by sharing one typed event/step model between `demoTraces.ts` and the backend.

---

## 🔌 API (FastAPI)

| Endpoint | Description |
|---|---|
| `GET /health` | Liveness probe |
| `GET /api/workflows` | Workflow templates (diligence demo, support triage) |
| `POST /api/runs` | Start a run → `{run_id, levels, stream_url}` (`auto_approve` for demo) |
| `GET /api/runs/{run_id}/events` | **SSE stream** of live step events |
| `POST /api/runs/{run_id}/approve` | Release / reject a human-in-the-loop gate |
| `GET /api/runs/{run_id}` | Final summary: results, cost, checkpoints |

```bash
curl -X POST localhost:8000/api/runs -H 'Content-Type: application/json' \
  -d '{"workflow_id":"diligence-v1","auto_approve":true}'
curl localhost:8000/api/runs/<run_id>/events   # SSE trace
```

No API keys anywhere — model pricing is a static public table in `cost_tracker.py`.

---

## 🗂️ Project structure

```
├── frontend/                      # React + TypeScript + Tailwind (dark-mode telemetry UI)
│   ├── src/components/
│   │   ├── WorkflowDAGView.tsx    # Live multi-step agent node execution graph
│   │   ├── ExecutionTraceLog.tsx  # Streaming step latency, token count & status drawer
│   │   ├── AgentMetricsBar.tsx    # KPI strip: success rate, avg latency, cost/run
│   │   └── ApprovalGateModal.tsx  # HITL pause/approve control for high-risk steps
│   ├── src/data/demoTraces.ts     # Realistic Demo Mode (works w/o API keys)
│   └── src/App.tsx                # Demo simulation engine + Live SSE mode
├── backend/
│   ├── engine/
│   │   ├── dag_runner.py          # Topological parallel scheduler, cycles, bounded retries, gates
│   │   ├── state_store.py         # Step checkpointing + replay-from-failure
│   │   └── cost_tracker.py        # Per-step token & USD accounting
│   ├── main.py                    # REST + SSE live trace API
│   └── tests/test_dag_runner.py   # Cycle / retry / checkpoint / gate / cost tests
├── scripts/
│   ├── benchmark_dag.py           # Sequential vs parallel chart (300 DPI)
│   └── capture_demo.py            # Playwright 1440×900 screenshots
├── docs/assets/                   # dashboard_overview.png · trace_inspector.png · dag_parallel_speedup.png
├── docker-compose.yml             # One-command frontend + backend
└── .github/workflows/ci.yml       # tsc --noEmit + build + pytest
```

## ✅ Tests & CI

```bash
python -m pytest backend/tests/ -q        # 9 tests: cycles, retries, checkpoint resume, gates, cost
cd frontend && npm run typecheck          # tsc --noEmit
```

GitHub Actions runs both suites on every push/PR.

---

*Positioning: my Lightspeed insider hook — built for **Lightspeed India Warpspeed '25**, refactored into a crisp, demonstrable multi-step agent execution control plane that any partner can inspect visually in 10 seconds.*
