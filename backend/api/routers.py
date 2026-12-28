"""HTTP routers: /v1 canonical + /api legacy alias (ADR-0003/0006/0009/0010).

Handlers are a behavioural port of the former monolith in `backend/main.py`,
plus: idempotent run creation, gate-decision metrics, and audit actor support
(the `actor` field already existed on Approval; the frontend sends it).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections.abc import AsyncIterator
from typing import Any

from backend.api.deps import AppContext, RunRecord
from backend.api.schemas import Approval, RunCreate
from backend.api.sse import format_sse
from backend.domain.workflows import WORKFLOWS
from backend.engine.dag_runner import GateError
from backend.observability import GATE_DECISIONS, GATE_WAIT, METRICS_CONTENT_TYPE, SSE_CONNECTIONS, metrics_payload
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

TERMINAL_EVENT_TYPES = ("run_completed", "run_cancelled")


def _workflow_steps(workflow_id: str) -> list[dict[str, Any]]:
    for wf in WORKFLOWS:
        if wf["id"] == workflow_id:
            return list(wf["steps"])
    raise HTTPException(404, f"Unknown workflow '{workflow_id}'")


def _run_descriptor(ctx: AppContext, run_id: str) -> dict[str, Any]:
    meta = ctx.store.get_run_meta(run_id)
    nodes = list((meta or {}).get("nodes") or [])
    return {"run_id": run_id, "workflow_steps": len(nodes),
            "levels": ctx.levels_for(nodes) if nodes else [],
            "stream_url": f"/v1/runs/{run_id}/events"}


def build_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    store = ctx.store
    records = ctx.records

    @router.get("/health")
    def health() -> dict[str, Any]:
        def _loop_running() -> bool:
            try:
                asyncio.get_running_loop()
                return True
            except RuntimeError:
                return False
        return {"status": "ok", "service": "warpspeed-agent-dashboard",
                "runs_tracked": len(records),
                "live_tasks": len(asyncio.all_tasks()) if _loop_running() else 0}

    @router.get("/metrics")
    def metrics() -> Response:
        return Response(content=metrics_payload(), media_type=METRICS_CONTENT_TYPE)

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
    async def create_run(payload: RunCreate, request: Request) -> Any:
        idem_key = (request.headers.get("Idempotency-Key") or payload.idempotency_key or "").strip()
        if idem_key:
            existing = store.get_idempotent_run(idem_key)
            if existing is not None:
                # Idempotent replay: original run, no duplicate execution (ADR-0009).
                return Response(content=json.dumps(_run_descriptor(ctx, existing)),
                                media_type="application/json", status_code=200)
        workflow_id = payload.workflow_id or "diligence-v1"
        raw = payload.steps if payload.steps else _workflow_steps(workflow_id)
        runner = ctx.build_runner(payload.workflow_id or "custom", raw)
        if idem_key and not store.record_idempotency_key(idem_key, runner.run_id, workflow_id):
            winner = store.get_idempotent_run(idem_key)
            if winner is not None and winner != runner.run_id:
                return Response(content=json.dumps(_run_descriptor(ctx, winner)),
                                media_type="application/json", status_code=200)
        record = RunRecord(runner=runner, auto_approve=payload.auto_approve)
        records[runner.run_id] = record
        record.task = asyncio.create_task(ctx.drive(record))
        return {"run_id": runner.run_id, "workflow_steps": len(runner.nodes),
                "levels": runner.levels, "stream_url": f"/v1/runs/{runner.run_id}/events"}

    @router.get("/runs")
    def list_runs(limit: int = 100) -> dict[str, Any]:
        runs = []
        for meta in store.list_runs(limit=max(1, min(limit, 1000))):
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
        meta = store.get_run_meta(run_id)
        if record is None and meta is None:
            raise HTTPException(404, f"Unknown run '{run_id}'")
        if record is not None and record.summary is not None:
            return record.summary
        if record is not None:
            runner = record.runner
            return {"run_id": run_id, "status": meta["status"] if meta else "running",
                    "results": {sid: r.to_dict() for sid, r in runner.results.items()},
                    "cost": runner.cost_tracker.summary(),
                    "checkpoints": store.run_checkpoints(run_id),
                    "audit": store.list_audit(run_id)}
        assert meta is not None  # record is None here, and both-None raised above
        return {"run_id": run_id, "workflow_id": meta["workflow_id"], "status": meta["status"],
                "nodes": meta["nodes"], "created_at": meta["created_at"],
                "results": {}, "checkpoints": store.run_checkpoints(run_id),
                "audit": store.list_audit(run_id)}

    @router.get("/runs/{run_id}/events")
    async def run_events(run_id: str, request: Request) -> StreamingResponse:
        record = records.get(run_id)
        meta = store.get_run_meta(run_id)
        if record is None and meta is None:
            raise HTTPException(404, f"Unknown run '{run_id}'")
        last_header = request.headers.get("Last-Event-ID") or request.query_params.get("last_event_id")
        try:
            after_seq = int(last_header) if last_header else 0
        except ValueError:
            after_seq = 0

        async def gen() -> AsyncIterator[str]:
            queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=ctx.subscriber_queue_max)
            if record is not None:
                record.subscribers.add(queue)
            SSE_CONNECTIONS.inc()
            last = after_seq
            try:
                # Replay everything missed since Last-Event-ID, exactly once.
                for event in store.events_since(run_id, last):
                    yield format_sse(event)
                    last = int(event.get("seq", last))
                    if event.get("type") in TERMINAL_EVENT_TYPES:
                        return
                if record is None or (record.task is not None and record.task.done()):
                    return
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=ctx.heartbeat_s)
                    except TimeoutError:
                        yield ": heartbeat\n\n"
                        continue
                    if event.get("type") == "resync_required":
                        yield format_sse({"type": "resync_required", "run_id": run_id})
                        for missed in store.events_since(run_id, last):
                            yield format_sse(missed)
                            last = int(missed.get("seq", last))
                            if missed.get("type") in TERMINAL_EVENT_TYPES:
                                return
                        continue
                    seq = int(event.get("seq", 0))
                    if seq <= last:
                        continue  # already replayed — exactly once
                    yield format_sse(event)
                    last = seq
                    if event.get("type") in TERMINAL_EVENT_TYPES:
                        return
            finally:
                SSE_CONNECTIONS.dec()
                if record is not None:
                    record.subscribers.discard(queue)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    def _observe_gate(run_id: str, step_id: str, decision: str) -> None:
        GATE_DECISIONS.labels(decision=decision).inc()
        raised = ctx.gate_raised_at.pop((run_id, step_id), None)
        if raised is not None:
            GATE_WAIT.observe(max(0.0, time.time() - raised))

    @router.post("/runs/{run_id}/approve")
    async def approve_step(run_id: str, body: Approval) -> dict[str, Any]:
        record = records.get(run_id)
        meta = store.get_run_meta(run_id)
        if record is None and meta is None:
            raise HTTPException(404, f"Unknown run '{run_id}'")
        step_id = body.step_id
        if step_id is None:
            # infer the gated step whose pending token matches
            for gate in store.pending_gates():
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
            _observe_gate(run_id, step_id, body.decision)
            return {"run_id": run_id, "step_id": step_id, "decision": body.decision,
                    "actor": actor, "applied": "live"}
        # No live runner (e.g. after restart): consume + audit in the store;
        # the decision is honoured when the run is resumed.
        result = store.consume_gate(run_id, step_id, body.token, body.decision, actor)
        if not result["ok"]:
            raise HTTPException(409, str(result["reason"]))
        gate = store.get_gate(run_id, step_id) or {}
        node: dict[str, Any] = next((n for n in (meta["nodes"] if meta else []) if n.get("id") == step_id), {})
        payload = {"step_id": step_id, "agent": node.get("agent", ""), "task": node.get("task", ""),
                   "depends_on": node.get("depends_on", []), "model": node.get("model", "")}
        store.append_audit(
            run_id, step_id, actor, body.decision,
            token_hash=hashlib.sha256(body.token.encode()).hexdigest(),
            payload_hash=hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
            payload=payload)
        _observe_gate(run_id, step_id, body.decision)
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
            summary = await asyncio.wait_for(asyncio.shield(record.task), timeout=ctx.heartbeat_s + 10)
        except TimeoutError:
            raise HTTPException(504, "run did not stop within the teardown window") from None
        return {"run_id": run_id, "status": summary.get("status", "cancelled"), "already_terminal": False}

    @router.post("/runs/{run_id}/resume", status_code=202)
    async def resume_run(run_id: str) -> dict[str, Any]:
        existing = records.get(run_id)
        if existing is not None and existing.task is not None and not existing.task.done():
            raise HTTPException(409, "run is already live")
        meta = store.get_run_meta(run_id)
        if meta is None or not meta.get("nodes"):
            raise HTTPException(404, f"No resumable run '{run_id}'")
        runner = ctx.build_runner(meta.get("workflow_id", ""), list(meta["nodes"]), run_id=run_id)
        record = RunRecord(runner=runner, summary=None)
        records[run_id] = record
        record.task = asyncio.create_task(ctx.drive(record))
        return {"run_id": run_id, "resumed": True, "stream_url": f"/v1/runs/{run_id}/events"}

    @router.get("/runs/{run_id}/audit")
    def get_audit(run_id: str) -> dict[str, Any]:
        if store.get_run_meta(run_id) is None and run_id not in records:
            raise HTTPException(404, f"Unknown run '{run_id}'")
        return {"run_id": run_id, "audit": store.list_audit(run_id)}

    @router.get("/runs/{run_id}/gates")
    def get_gates(run_id: str) -> dict[str, Any]:
        meta = store.get_run_meta(run_id)
        if meta is None and run_id not in records:
            raise HTTPException(404, f"Unknown run '{run_id}'")
        gates = []
        for node in (meta["nodes"] if meta else []):
            if node.get("requires_approval"):
                row = store.get_gate(run_id, str(node["id"]))
                if row is not None:
                    gates.append({k: row[k] for k in
                                  ("step_id", "status", "decision", "actor", "expires_at",
                                   "created_at", "decided_at")})
        return {"run_id": run_id, "gates": gates}

    return router


__all__ = ["build_router", "TERMINAL_EVENT_TYPES"]
