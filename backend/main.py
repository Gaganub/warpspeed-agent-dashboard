"""WarpSpeed Agent Dashboard API — REST + SSE, versioned at /v1 (ADR-0003/0006).

Run:  uvicorn backend.main:app --port 8000        (docs at /docs)

Endpoints (canonical /v1; legacy /api aliases kept for one release):
  GET  /v1/health
  GET  /v1/workflows | /v1/workflows/{id}
  POST /v1/runs                     start a run (202)
  GET  /v1/runs                     run history (from checkpoint store)
  GET  /v1/runs/{id}                live state or final summary
  GET  /v1/runs/{id}/events         SSE stream; Last-Event-ID resume + heartbeat
  POST /v1/runs/{id}/approve        {token, decision, actor} — single-use gate token
  POST /v1/runs/{id}/cancel         tear down a live run → status `cancelled`
  POST /v1/runs/{id}/resume         rebuild a runner after restart/failure
  GET  /v1/runs/{id}/audit          append-only gate decision log
  GET  /v1/runs/{id}/gates          gate rows for the run

State (runs, checkpoints, gates, events, audit) lives in SQLite (WAL);
restarting the process loses nothing committed (ADR-0001/0002).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.engine.cost_tracker import CostTracker
from backend.engine.dag_runner import DAGNode, DAGRunner, GateError
from backend.engine.state_store import StateStore


# ---------------------------------------------------------------------------
# Structured JSON logging (run_id/step_id correlation)
# ---------------------------------------------------------------------------
class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "run_id": getattr(record, "run_id", ""),
            "step_id": getattr(record, "step_id", ""),
        }
        if record.exc_info and record.exc_info[0] is not None:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(os.environ.get("LOG_LEVEL", "INFO"))


LOGGER = logging.getLogger("warpspeed.api")

# ---------------------------------------------------------------------------
# Demo workflows (also drive frontend Demo Mode)
# ---------------------------------------------------------------------------
DEMO_WORKFLOW: dict[str, Any] = {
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
         "approval_expiry_s": 300,
         "approx_input_tokens": 2800, "approx_output_tokens": 1500, "latency_ms": 1900},
        {"id": "memo", "agent": "Drafting Agent", "task": "Draft IC memo with recommendation and term-sheet risks.",
         "depends_on": ["risk"], "model": "gpt-4o", "approx_input_tokens": 3600, "approx_output_tokens": 2900, "latency_ms": 2400},
    ],
}
SUPPORT_WORKFLOW: dict[str, Any] = {
    "id": "support-triage-v1",
    "name": "Support Ticket Triage",
    "description": "Classify, enrich and draft replies for inbound support tickets.",
    "steps": [
        {"id": "classify", "agent": "Classifier", "task": "Classify ticket intent and priority.",
         "depends_on": [], "model": "gpt-4o-mini", "approx_input_tokens": 900, "approx_output_tokens": 300, "latency_ms": 700},
        {"id": "enrich", "agent": "Enrichment Agent", "task": "Attach account history and telemetry.",
         "depends_on": ["classify"], "model": "gpt-4o-mini", "approx_input_tokens": 1400, "approx_output_tokens": 500, "latency_ms": 1000},
        {"id": "draft", "agent": "Reply Agent", "task": "Draft resolution reply for human send.",
         "depends_on": ["enrich"], "model": "gpt-4o", "requires_approval": True, "approval_expiry_s": 300,
         "approx_input_tokens": 1100, "approx_output_tokens": 800, "latency_ms": 1300},
    ],
}
WORKFLOWS: list[dict[str, Any]] = [DEMO_WORKFLOW, SUPPORT_WORKFLOW]

MAX_STEPS = 100
TERMINAL_EVENT_TYPES = ("run_completed", "run_cancelled")


class RunCreate(BaseModel):
    workflow_id: str | None = None
    steps: list[dict[str, Any]] | None = None
    auto_approve: bool = False  # explicit policy: gates auto-approved by token


class Approval(BaseModel):
    token: str = Field(description="Single-use gate token from the approval_required SSE event")
    step_id: str | None = Field(default=None, description="Gate step; inferred from token if omitted")
    decision: str = Field(default="approve", pattern="^(approve|reject)$")
    actor: str = "operator"


@dataclass
class RunRecord:
    runner: DAGRunner
    task: asyncio.Task[dict[str, Any]] | None = None
    summary: dict[str, Any] | None = None
    auto_approve: bool = False
    subscribers: set[asyncio.Queue[dict[str, Any]]] = field(default_factory=set)


def _sse(event: dict[str, Any]) -> str:
    seq = event.get("seq")
    lines = []
    if seq is not None:
        lines.append(f"id: {seq}")
    lines.append(f"event: {event.get('type', 'message')}")
    lines.append(f"data: {json.dumps(event)}")
    return "\n".join(lines) + "\n\n"


def _workflow_steps(workflow_id: str) -> list[dict[str, Any]]:
    for wf in WORKFLOWS:
        if wf["id"] == workflow_id:
            return list(wf["steps"])
    raise HTTPException(404, f"Unknown workflow '{workflow_id}'")


def fanout(subscribers: set[asyncio.Queue[dict[str, Any]]], stamped: dict[str, Any]) -> None:
    """Offer an event to every subscriber without blocking the producer.

    Slow-consumer policy (ADR-0003): a full bounded queue has its backlog
    dropped and receives a single `resync_required` marker; the SSE
    generator then replays the gap from the persisted event log. Producers
    (the scheduler) never block on a consumer.
    """
    for q in list(subscribers):
        try:
            q.put_nowait(stamped)
        except asyncio.QueueFull:
            while not q.empty():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    break
            with contextlib.suppress(asyncio.QueueFull):
                q.put_nowait({"type": "resync_required", "run_id": stamped.get("run_id", ""),
                              "seq": stamped.get("seq"), "ts": time.time()})


def create_app(store: StateStore | None = None, heartbeat_s: float | None = None,
               subscriber_queue_max: int = 1000) -> FastAPI:
    configure_logging()
    state_store = store or StateStore(os.environ.get("WARPSPEED_DB_PATH", "backend/state.db"))
    heartbeat = float(os.environ.get("SSE_HEARTBEAT_S", "15")) if heartbeat_s is None else heartbeat_s
    records: dict[str, RunRecord] = {}

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        # Startup recovery: runs gated when the process died return to
        # awaiting_approval; other in-flight runs are marked interrupted.
        for gate in state_store.pending_gates():
            meta = state_store.get_run_meta(gate["run_id"])
            if meta and meta["status"] not in ("completed", "failed"):
                state_store.set_run_status(gate["run_id"], "awaiting_approval")
        for run in state_store.list_runs(limit=1000):
            if run["status"] == "running":
                state_store.set_run_status(run["run_id"], "interrupted")
        LOGGER.info("startup recovery complete", extra={"run_id": "", "step_id": ""})
        yield

    app = FastAPI(
        title="WarpSpeed Agent Dashboard API",
        description="Multi-step agent workflow orchestration & observability — "
                    "Lightspeed India Warpspeed '25. Control-plane build: persisted "
                    "checkpoints, token gates, SSE replay.",
        version="2.0.0",
        lifespan=lifespan,
    )
    origins = [o.strip() for o in os.environ.get("CORS_ORIGINS", "*").split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware, allow_origins=origins, allow_credentials=False,
        allow_methods=["*"], allow_headers=["*"],
    )

    # -- event fan-out -----------------------------------------------------
    def broadcaster(run_id: str) -> Any:
        def on_event(event: dict[str, Any]) -> None:
            seq = state_store.append_event(run_id, event)
            stamped = {**event, "seq": seq}
            record = records.get(run_id)
            if record is None:
                return
            fanout(record.subscribers, stamped)
            if event.get("type") == "approval_required" and record.auto_approve:
                runner = record.runner
                step_id = str(event.get("step_id"))
                token = str(event.get("approval_token"))

                async def _auto() -> None:
                    try:
                        await runner.approve(step_id, token, actor="policy:auto_approve")
                    except Exception:
                        LOGGER.exception("auto-approve failed", extra={"run_id": run_id, "step_id": step_id})
                asyncio.get_running_loop().create_task(_auto())
        return on_event

    def build_runner(workflow_id: str, raw_steps: list[dict[str, Any]],
                     run_id: str | None = None) -> DAGRunner:
        if len(raw_steps) > MAX_STEPS:
            raise HTTPException(422, f"workflow has {len(raw_steps)} steps; max is {MAX_STEPS}")
        try:
            nodes = [DAGNode(**{k: v for k, v in s.items() if k in DAGNode.__dataclass_fields__})
                     for s in raw_steps]
            rid = run_id or uuid.uuid4().hex[:12]
            return DAGRunner(nodes, state_store=state_store, cost_tracker=CostTracker(),
                             on_event=broadcaster(rid), run_id=rid, workflow_id=workflow_id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    async def drive(record: RunRecord) -> dict[str, Any]:
        try:
            record.summary = await record.runner.run()
        except Exception:
            LOGGER.exception("run driver crashed", extra={"run_id": record.runner.run_id, "step_id": ""})
            record.summary = {"run_id": record.runner.run_id, "status": "failed",
                              "results": {}, "cost": record.runner.cost_tracker.summary(),
                              "checkpoints": state_store.run_checkpoints(record.runner.run_id)}
        return record.summary

    router = APIRouter()

    @router.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "service": "warpspeed-agent-dashboard",
                "runs_tracked": len(records),
                "live_tasks": len(asyncio.all_tasks()) if _loop_running() else 0}

    def _loop_running() -> bool:
        try:
            asyncio.get_running_loop()
            return True
        except RuntimeError:
            return False

    @router.get("/workflows")
    def list_workflows() -> dict[str, Any]:
        return {"workflows": WORKFLOWS}

    @router.get("/workflows/{workflow_id}")
    def get_workflow(workflow_id: str) -> dict[str, Any]:
        for wf in WORKFLOWS:
            if wf["id"] == workflow_id:
                return wf
        raise HTTPException(404, f"Unknown workflow '{workflow_id}'")

    @router.post("/runs", status_code=202)
    async def create_run(payload: RunCreate) -> dict[str, Any]:
        raw = payload.steps if payload.steps else _workflow_steps(payload.workflow_id or "diligence-v1")
        runner = build_runner(payload.workflow_id or "custom", raw)
        record = RunRecord(runner=runner, auto_approve=payload.auto_approve)
        records[runner.run_id] = record
        record.task = asyncio.create_task(drive(record))
        return {"run_id": runner.run_id, "workflow_steps": len(runner.nodes),
                "levels": runner.levels, "stream_url": f"/v1/runs/{runner.run_id}/events"}

    @router.get("/runs")
    def list_runs(limit: int = 100) -> dict[str, Any]:
        runs = []
        for meta in state_store.list_runs(limit=max(1, min(limit, 1000))):
            counts: dict[str, int] = {}
            for cp in meta.pop("checkpoints", []):
                counts[cp["status"]] = counts.get(cp["status"], 0) + 1
            meta["status_counts"] = counts
            rec = records.get(str(meta["run_id"]))
            meta["live"] = rec is not None and rec.task is not None and not rec.task.done()
            runs.append(meta)
        return {"runs": runs}

    @router.get("/runs/{run_id}")
    def get_run(run_id: str) -> dict[str, Any]:
        record = records.get(run_id)
        meta = state_store.get_run_meta(run_id)
        if record is None and meta is None:
            raise HTTPException(404, f"Unknown run '{run_id}'")
        if record is not None and record.summary is not None:
            return record.summary
        if record is not None:
            runner = record.runner
            return {"run_id": run_id, "status": meta["status"] if meta else "running",
                    "results": {sid: r.to_dict() for sid, r in runner.results.items()},
                    "cost": runner.cost_tracker.summary(),
                    "checkpoints": state_store.run_checkpoints(run_id),
                    "audit": state_store.list_audit(run_id)}
        assert meta is not None  # record is None here, and both-None raised above
        return {"run_id": run_id, "workflow_id": meta["workflow_id"], "status": meta["status"],
                "nodes": meta["nodes"], "created_at": meta["created_at"],
                "results": {}, "checkpoints": state_store.run_checkpoints(run_id),
                "audit": state_store.list_audit(run_id)}

    @router.get("/runs/{run_id}/events")
    async def run_events(run_id: str, request: Request) -> StreamingResponse:
        record = records.get(run_id)
        meta = state_store.get_run_meta(run_id)
        if record is None and meta is None:
            raise HTTPException(404, f"Unknown run '{run_id}'")
        last_header = request.headers.get("Last-Event-ID") or request.query_params.get("last_event_id")
        try:
            after_seq = int(last_header) if last_header else 0
        except ValueError:
            after_seq = 0

        async def gen() -> AsyncIterator[str]:
            queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=subscriber_queue_max)
            live_seen = record is not None
            if live_seen and record is not None:
                record.subscribers.add(queue)
            last = after_seq
            try:
                # Replay everything missed since Last-Event-ID, exactly once.
                for event in state_store.events_since(run_id, last):
                    yield _sse(event)
                    last = int(event.get("seq", last))
                    if event.get("type") in TERMINAL_EVENT_TYPES:
                        return
                if record is None or (record.task is not None and record.task.done()):
                    return
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=heartbeat)
                    except TimeoutError:
                        yield ": heartbeat\n\n"
                        continue
                    if event.get("type") == "resync_required":
                        yield _sse({"type": "resync_required", "run_id": run_id})
                        for missed in state_store.events_since(run_id, last):
                            yield _sse(missed)
                            last = int(missed.get("seq", last))
                            if missed.get("type") in TERMINAL_EVENT_TYPES:
                                return
                        continue
                    seq = int(event.get("seq", 0))
                    if seq <= last:
                        continue  # already replayed — exactly once
                    yield _sse(event)
                    last = seq
                    if event.get("type") in TERMINAL_EVENT_TYPES:
                        return
            finally:
                if record is not None:
                    record.subscribers.discard(queue)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @router.post("/runs/{run_id}/approve")
    async def approve_step(run_id: str, body: Approval) -> dict[str, Any]:
        record = records.get(run_id)
        meta = state_store.get_run_meta(run_id)
        if record is None and meta is None:
            raise HTTPException(404, f"Unknown run '{run_id}'")
        step_id = body.step_id
        if step_id is None:
            # infer the gated step whose pending token matches
            for gate in state_store.pending_gates():
                if gate["run_id"] == run_id and gate["token"] == body.token:
                    step_id = gate["step_id"]
                    break
            if step_id is None:
                raise HTTPException(409, "token does not match any pending gate for this run")
        actor = body.actor or "operator"
        if record is not None and record.task is not None and not record.task.done():
            try:
                await record.runner.decide_gate(step_id, body.token, body.decision, actor)
            except GateError as exc:
                raise HTTPException(409, str(exc)) from exc
            return {"run_id": run_id, "step_id": step_id, "decision": body.decision,
                    "actor": actor, "applied": "live"}
        # No live runner (e.g. after restart): consume + audit in the store;
        # the decision is honoured when the run is resumed.
        result = state_store.consume_gate(run_id, step_id, body.token, body.decision, actor)
        if not result["ok"]:
            raise HTTPException(409, str(result["reason"]))
        gate = state_store.get_gate(run_id, step_id) or {}
        node: dict[str, Any] = next((n for n in (meta["nodes"] if meta else []) if n.get("id") == step_id), {})
        payload = {"step_id": step_id, "agent": node.get("agent", ""), "task": node.get("task", ""),
                   "depends_on": node.get("depends_on", []), "model": node.get("model", "")}
        state_store.append_audit(
            run_id, step_id, actor, body.decision,
            token_hash=hashlib.sha256(body.token.encode()).hexdigest(),
            payload_hash=hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
            payload=payload)
        _ = gate
        return {"run_id": run_id, "step_id": step_id, "decision": body.decision,
                "actor": actor, "applied": "stored", "note": "POST /resume to continue the run"}

    @router.post("/runs/{run_id}/cancel")
    async def cancel_run(run_id: str) -> dict[str, Any]:
        record = records.get(run_id)
        if record is None:
            raise HTTPException(404, f"Unknown run '{run_id}'")
        if record.task is None or record.task.done():
            return {"run_id": run_id, "status": (record.summary or {}).get("status", "completed"),
                    "already_terminal": True}
        record.runner.request_cancel()
        record.task.cancel()
        try:
            summary = await asyncio.wait_for(asyncio.shield(record.task), timeout=heartbeat + 10)
        except TimeoutError:
            raise HTTPException(504, "run did not stop within the teardown window") from None
        return {"run_id": run_id, "status": summary.get("status", "cancelled"), "already_terminal": False}

    @router.post("/runs/{run_id}/resume", status_code=202)
    async def resume_run(run_id: str) -> dict[str, Any]:
        existing = records.get(run_id)
        if existing is not None and existing.task is not None and not existing.task.done():
            raise HTTPException(409, "run is already live")
        meta = state_store.get_run_meta(run_id)
        if meta is None or not meta.get("nodes"):
            raise HTTPException(404, f"No resumable run '{run_id}'")
        runner = build_runner(meta.get("workflow_id", ""), list(meta["nodes"]), run_id=run_id)
        record = RunRecord(runner=runner, summary=None)
        records[run_id] = record
        record.task = asyncio.create_task(drive(record))
        return {"run_id": run_id, "resumed": True, "stream_url": f"/v1/runs/{run_id}/events"}

    @router.get("/runs/{run_id}/audit")
    def get_audit(run_id: str) -> dict[str, Any]:
        if state_store.get_run_meta(run_id) is None and run_id not in records:
            raise HTTPException(404, f"Unknown run '{run_id}'")
        return {"run_id": run_id, "audit": state_store.list_audit(run_id)}

    @router.get("/runs/{run_id}/gates")
    def get_gates(run_id: str) -> dict[str, Any]:
        meta = state_store.get_run_meta(run_id)
        if meta is None and run_id not in records:
            raise HTTPException(404, f"Unknown run '{run_id}'")
        gates = []
        for node in (meta["nodes"] if meta else []):
            if node.get("requires_approval"):
                row = state_store.get_gate(run_id, str(node["id"]))
                if row is not None:
                    gates.append({k: row[k] for k in
                                  ("step_id", "status", "decision", "actor", "expires_at",
                                   "created_at", "decided_at")})
        return {"run_id": run_id, "gates": gates}

    app.include_router(router, prefix="/v1")
    app.include_router(router, prefix="/api")  # legacy alias, one release

    @app.get("/health")
    def root_health() -> dict[str, Any]:
        return health()

    return app


app = create_app()
