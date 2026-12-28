"""Edge-branch coverage: cost props, store gate edges, runner cancel paths, API 404s/resync."""

import asyncio
import json
import logging
import time

import pytest
from backend.engine.cost_tracker import CostTracker
from backend.engine.dag_runner import (
    DAGNode,
    DAGRunner,
    GateError,
    StepStatus,
    parallel_lower_bound_ms,
    sequential_baseline_ms,
)
from backend.engine.state_store import StateStore
from backend.main import JsonFormatter, create_app
from fastapi.testclient import TestClient


# ------------------------------------------------------------------- cost
def test_cost_properties_reset_and_empty_avg():
    ct = CostTracker()
    assert ct.avg_latency_ms == 0
    assert ct.summary()["steps"] == []
    ct.record_attempt("s", "A", "gpt-4o", 1, 1000, 500, 10, "failed", "x")
    ct.record("s", "A", "gpt-4o", 1000, 500, 12)
    assert ct.attempt_tokens == 1500
    assert ct.attempt_usd > 0
    assert ct.total_tokens == ct.committed_tokens == 1500
    assert ct.total_usd == ct.committed_usd
    assert ct.avg_latency_ms == 12
    assert [a.outcome for a in ct.attempts] == ["failed"]
    ct.reset()
    assert ct.steps == [] and ct.attempts == [] and ct.committed_usd == 0.0


# ------------------------------------------------------------------ store
def test_gate_unknown_expired_recreate_and_expire():
    store = StateStore()
    assert store.consume_gate("nope", "g", "t", "approve") == {"ok": False, "reason": "gate_not_found", "gate": None}
    store.get_or_create_gate("r", "g", "old", expires_at=1000.0)  # already expired at wall-clock now
    row = store.get_or_create_gate("r", "g", "new-tok", expires_at=None)
    assert row["token"] == "new-tok" and row["status"] == "pending"  # expired pending recreated
    assert store.expire_gate("r", "g") is True
    assert store.expire_gate("r", "g") is False  # no longer pending
    assert store.get_gate("r", "g")["status"] == "expired"


# ----------------------------------------------------------------- runner
def test_helpers_from_dict_and_bounds():
    runner = DAGRunner.from_dict({"steps": [
        {"id": "a", "agent": "A", "task": "a", "latency_ms": 100},
        {"id": "b", "agent": "B", "task": "b", "depends_on": ["a"], "latency_ms": 50},
        {"id": "c", "agent": "C", "task": "c", "depends_on": ["a"], "latency_ms": 30},
    ]}, state_store=StateStore(), cost_tracker=CostTracker())
    nodes = list(runner.nodes.values())
    assert sequential_baseline_ms(nodes) == 180
    assert parallel_lower_bound_ms(runner) == 150  # a(100) -> b(50)


def test_on_event_failure_never_breaks_execution():
    def bad(_event):
        raise RuntimeError("observer down")
    runner = DAGRunner([DAGNode(id="a", agent="A", task="a", latency_ms=1)],
                       state_store=StateStore(), cost_tracker=CostTracker(), on_event=bad)
    summary = asyncio.run(runner.run())
    assert summary["status"] == "completed"


def test_decide_gate_rejects_unknown_decision():
    runner = DAGRunner([DAGNode(id="g", agent="G", task="g", requires_approval=True, latency_ms=1)],
                       state_store=StateStore(), cost_tracker=CostTracker())

    async def go():
        with pytest.raises(GateError, match="unknown decision"):
            await runner.decide_gate("g", "tok", "shrug")
    asyncio.run(go())


def test_cancel_between_levels_marks_remaining_cancelled():
    holder: dict = {}

    def on_event(event):
        if event["type"] == "step_completed" and event.get("step_id") == "a":
            holder["runner"].request_cancel()

    runner = DAGRunner(
        [DAGNode(id="a", agent="A", task="a", latency_ms=5),
         DAGNode(id="b", agent="B", task="b", depends_on=["a"], latency_ms=5),
         DAGNode(id="c", agent="C", task="c", depends_on=["b"], latency_ms=5)],
        state_store=StateStore(), cost_tracker=CostTracker(), on_event=on_event)
    holder["runner"] = runner
    summary = asyncio.run(runner.run())
    assert summary["status"] == "cancelled"
    assert runner.results["a"].status == StepStatus.COMPLETED
    assert runner.results["b"].status == StepStatus.CANCELLED
    assert runner.results["c"].status == StepStatus.CANCELLED


def test_prior_decision_honoured_on_resume_without_representing():
    store = StateStore()
    nodes = [DAGNode(id="risk", agent="R", task="r", requires_approval=True, latency_ms=1)]
    runner = DAGRunner(nodes, state_store=store, cost_tracker=CostTracker(), run_id="run-x")
    store.get_or_create_gate("run-x", "risk", "tok1", None)
    assert store.consume_gate("run-x", "risk", "tok1", "approve", actor="ops")["ok"] is True
    store.append_audit("run-x", "risk", "ops", "approve", token_hash="h", payload_hash="p", payload={})

    async def go():
        return await runner.resume()
    summary = asyncio.run(go())
    assert summary["status"] == "completed"
    assert runner.results["risk"].status == StepStatus.COMPLETED


def test_json_formatter_includes_exception():
    fmt = JsonFormatter()
    try:
        raise ValueError("boom")
    except ValueError:
        record = logging.LogRecord("t", logging.ERROR, __file__, 1, "failed", (), sys_exc())
    out = json.loads(fmt.format(record))
    assert out["level"] == "ERROR" and "boom" in out["exception"]


def sys_exc():
    import sys
    return sys.exc_info()


# -------------------------------------------------------------------- API
def test_api_edge_endpoints(tmp_path):
    store = StateStore(tmp_path / "edge.db")
    # a stale 'running' row must be flipped to interrupted by startup recovery
    store.create_run("stale1", "wf")
    store.set_run_status("stale1", "running")
    client = TestClient(create_app(store=store, heartbeat_s=0.2))
    with client:
        assert store.get_run_meta("stale1")["status"] == "interrupted"
        assert client.get("/v1/workflows/diligence-v1").status_code == 200
        assert client.get("/v1/runs/ghost/events").status_code == 404
        assert client.get("/v1/runs/ghost/audit").status_code == 404
        assert client.get("/v1/runs/ghost/gates").status_code == 404
        assert client.post("/v1/runs/ghost/approve", json={"token": "x"}).status_code == 404
        assert client.post("/v1/runs/ghost/cancel").status_code == 404
        assert client.post("/v1/runs/ghost/resume").status_code == 404
        # resume of a live run → 409
        run_id = client.post("/v1/runs", json={"steps": [
            {"id": "a", "agent": "A", "task": "a", "depends_on": [], "model": "gpt-4o-mini",
             "approx_input_tokens": 10, "approx_output_tokens": 10, "latency_ms": 400},
        ]}).json()["run_id"]
        assert client.post(f"/v1/runs/{run_id}/resume").status_code == 409
        # cancel a finished run → already_terminal
        for _ in range(60):
            if client.get(f"/v1/runs/{run_id}").json().get("status") == "completed":
                break
            time.sleep(0.05)
        again = client.post(f"/v1/runs/{run_id}/cancel")
        assert again.status_code == 200 and again.json()["already_terminal"] is True


def test_fanout_slow_consumer_resync_marker():
    """Bounded-queue overflow drops backlog and emits resync_required (ADR-0003)."""
    from backend.main import fanout

    full: asyncio.Queue = asyncio.Queue(maxsize=2)
    full.put_nowait({"seq": 1})
    full.put_nowait({"seq": 2})
    ok: asyncio.Queue = asyncio.Queue(maxsize=10)
    fanout({full, ok}, {"type": "step_completed", "seq": 3, "run_id": "r1"})
    assert ok.get_nowait()["seq"] == 3  # healthy consumer unaffected
    marker = full.get_nowait()
    assert marker["type"] == "resync_required" and marker["run_id"] == "r1"
    assert marker["seq"] == 3  # marker carries the gap position; events replay from store
    assert full.empty()  # backlog dropped, not silently kept
