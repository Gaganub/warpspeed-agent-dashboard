"""WarpSpeed Agent Dashboard — FastAPI orchestration API + SSE live trace stream.

Run:  uvicorn backend.main:app --reload --port 8000
Docs: http://localhost:8000/docs

Endpoints
---------
GET  /health                 liveness probe
GET  /api/workflows          canned workflow templates (incl. diligence demo)
POST /api/runs               start a run -> {run_id}
GET  /api/runs/{run_id}/events   SSE stream of step events (live trace)
POST /api/runs/{run_id}/approve  release a human-in-the-loop gate
POST /api/runs/{run_id}/reject   reject at the gate (downstream skipped)
GET  /api/runs/{run_id}      final summary (results, cost, checkpoints)
"""

from __future__ import annotations

import asyncio
import json
import queue
import uuid
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.engine.cost_tracker import CostTracker
from backend.engine.dag_runner import DAGNode, DAGRunner
from backend.engine.state_store import StateStore

app = FastAPI(
    title="WarpSpeed Agent Dashboard API",
    description="Multi-step agent workflow orchestration & observability — "
                "built for Lightspeed India Warpspeed '25.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # local dev / demo preview only
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Demo workflow: enterprise deep-tech diligence (also drives frontend Demo Mode)
# ---------------------------------------------------------------------------
DEMO_WORKFLOW: Dict[str, Any] = {
    "id": "diligence-v1",
    "name": "Deep-Tech Diligence — Series B",
    "description": "Multi-agent diligence: research, financial + technical audit in parallel, "
                   "risk synthesis behind a human approval gate, IC memo drafting.",
    "steps": [
        {"id": "ingest", "agent": "Research Agent", "task": "Ingest data room: pitch deck, financials, cap table.",
         "depends_on": [], "model": "gpt-4o-mini", "approx_input_tokens": 8400, "approx_output_tokens": 1200, "latency_ms": 1400},
        {"id": "market", "agent": "Market Agent", "task": "Size TAM/SAM/SOM and map competitive landscape.",
         "depends_on": ["ingest"], "model": "gpt-4o", "approx_input_tokens": 3200, "approx_output_tokens": 2100, "latency_ms": 2200},
        {"id": "financials", "agent": "Finance Agent", "task": "Audit ARR, burn multiple, runway and unit economics.",
         "depends_on": ["ingest"], "model": "gpt-4o", "approx_input_tokens": 4100, "approx_output_tokens": 1800, "latency_ms": 2600},
        {"id": "technical", "agent": "Tech Audit Agent", "task": "Review architecture, infra costs and security posture.",
         "depends_on": ["ingest"], "model": "claude-sonnet", "approx_input_tokens": 5400, "approx_output_tokens": 2300, "latency_ms": 3100},
        {"id": "risk", "agent": "Risk Agent", "task": "Synthesize risk register across market, finance and tech tracks.",
         "depends_on": ["market", "financials", "technical"], "model": "gpt-4o", "requires_approval": True,
         "approx_input_tokens": 2800, "approx_output_tokens": 1500, "latency_ms": 1900},
        {"id": "memo", "agent": "Drafting Agent", "task": "Draft IC memo with recommendation and term-sheet risks.",
         "depends_on": ["risk"], "model": "gpt-4o", "approx_input_tokens": 3600, "approx_output_tokens": 2900, "latency_ms": 2400},
    ],
}

WORKFLOWS: List[Dict[str, Any]] = [
    DEMO_WORKFLOW,
    {
        "id": "support-triage-v1",
        "name": "Support Ticket Triage",
        "description": "Classify, enrich and draft replies for inbound support tickets.",
        "steps": [
            {"id": "classify", "agent": "Classifier", "task": "Classify ticket intent and priority.",
             "depends_on": [], "model": "gpt-4o-mini", "approx_input_tokens": 900, "approx_output_tokens": 300, "latency_ms": 700},
            {"id": "enrich", "agent": "Enrichment Agent", "task": "Attach account history and telemetry.",
             "depends_on": ["classify"], "model": "gpt-4o-mini", "approx_input_tokens": 1400, "approx_output_tokens": 500, "latency_ms": 1000},
            {"id": "draft", "agent": "Reply Agent", "task": "Draft resolution reply for human send.",
             "depends_on": ["enrich"], "model": "gpt-4o", "requires_approval": True,
             "approx_input_tokens": 1100, "approx_output_tokens": 800, "latency_ms": 1300},
        ],
    },
]

# Live runs: run_id -> {runner, queue, task, summary}
_runs: Dict[str, Dict[str, Any]] = {}
_state_store = StateStore()


class RunCreate(BaseModel):
    workflow_id: Optional[str] = None
    steps: Optional[List[Dict[str, Any]]] = None
    auto_approve: bool = False  # demo convenience: skip waiting at gates


class Approval(BaseModel):
    approved: bool = Field(default=True)
    note: Optional[str] = None


def _sse(event: dict) -> str:
    return f"event: {event.get('type', 'message')}\ndata: {json.dumps(event)}\n\n"


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "warpspeed-agent-dashboard", "runs_tracked": len(_runs)}


@app.get("/api/workflows")
def list_workflows() -> dict:
    return {"workflows": WORKFLOWS}


@app.get("/api/workflows/{workflow_id}")
def get_workflow(workflow_id: str) -> dict:
    for wf in WORKFLOWS:
        if wf["id"] == workflow_id:
            return wf
    raise HTTPException(404, f"Unknown workflow '{workflow_id}'")


def _build_runner(payload: RunCreate) -> DAGRunner:
    if payload.steps:
        raw = payload.steps
    else:
        wf = next((w for w in WORKFLOWS if w["id"] == (payload.workflow_id or "diligence-v1")), None)
        if wf is None:
            raise HTTPException(404, f"Unknown workflow '{payload.workflow_id}'")
        raw = wf["steps"]
    nodes = [DAGNode(**{k: v for k, v in s.items() if k in DAGNode.__dataclass_fields__}) for s in raw]
    run_id = uuid.uuid4().hex[:12]
    q: "queue.Queue[dict]" = queue.Queue()

    def on_event(event: dict) -> None:
        q.put(event)

    runner = DAGRunner(nodes, state_store=_state_store, cost_tracker=CostTracker(), on_event=on_event)
    runner.run_id = run_id
    return runner, q


@app.post("/api/runs", status_code=202)
async def create_run(payload: RunCreate) -> dict:
    try:
        runner, q = _build_runner(payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    run_id = runner.run_id
    rec: Dict[str, Any] = {"runner": runner, "queue": q, "task": None, "summary": None, "auto_approve": payload.auto_approve}
    _runs[run_id] = rec

    async def _drive() -> None:
        # Auto-approve policy (demo): release gates as they appear.
        async def _watcher() -> None:
            seen = 0
            while True:
                if payload.auto_approve:
                    # poll cheaply; events also land in q
                    await asyncio.sleep(0.05)
                    # approve pending gate if awaiting
                    st = runner.results.get("risk") or runner.results.get("draft")
                    if st is not None and st.status.value == "awaiting_approval":
                        await runner.approve()
                if rec["task"] and rec["task"].done():
                    break
                await asyncio.sleep(0.05)

        watcher = asyncio.create_task(_watcher())
        try:
            rec["summary"] = await runner.run()
        finally:
            watcher.cancel()

    rec["task"] = asyncio.create_task(_drive())
    return {"run_id": run_id, "workflow_steps": len(runner.nodes), "levels": runner.levels,
            "stream_url": f"/api/runs/{run_id}/events"}


@app.get("/api/runs/{run_id}/events")
async def run_events(run_id: str) -> StreamingResponse:
    rec = _runs.get(run_id)
    if rec is None:
        raise HTTPException(404, f"Unknown run '{run_id}'")
    q: queue.Queue = rec["queue"]

    async def gen():
        yield _sse({"type": "subscribed", "run_id": run_id})
        while True:
            try:
                event = q.get_nowait()
            except queue.Empty:
                if rec["task"] and rec["task"].done():
                    # drain anything left, then close
                    while True:
                        try:
                            yield _sse(q.get_nowait())
                        except queue.Empty:
                            break
                    if rec["summary"]:
                        yield _sse({"type": "final_summary", **rec["summary"]})
                    break
                await asyncio.sleep(0.05)
                continue
            yield _sse(event)
            if event.get("type") == "run_completed":
                if rec["summary"]:
                    yield _sse({"type": "final_summary", **rec["summary"]})
                break

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/runs/{run_id}/approve")
async def approve_step(run_id: str, body: Approval) -> dict:
    rec = _runs.get(run_id)
    if rec is None:
        raise HTTPException(404, f"Unknown run '{run_id}'")
    runner: DAGRunner = rec["runner"]
    if body.approved:
        await runner.approve()
    else:
        await runner.reject()
    return {"run_id": run_id, "approved": body.approved, "note": body.note}


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict:
    rec = _runs.get(run_id)
    if rec is None:
        raise HTTPException(404, f"Unknown run '{run_id}'")
    if rec["summary"]:
        return rec["summary"]
    runner: DAGRunner = rec["runner"]
    return {
        "run_id": run_id,
        "status": "running",
        "results": {sid: r.to_dict() for sid, r in runner.results.items()},
        "cost": runner.cost_tracker.summary(),
        "checkpoints": _state_store.run_checkpoints(run_id),
    }
