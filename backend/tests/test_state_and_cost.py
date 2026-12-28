"""StateStore (SQLite WAL) + CostTracker tests, incl. crash-kill proof."""

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from backend.engine.cost_tracker import CostTracker
from backend.engine.state_store import Checkpoint, StateStore

ROOT = Path(__file__).resolve().parents[2]


# ------------------------------------------------------------------ cost
def test_cost_math_and_rollup_exactness():
    ct = CostTracker()
    ct.record("s1", "Agent", "gpt-4o-mini", 1_000_000, 1_000_000, 100)  # $0.15 + $0.60
    ct.record("s2", "Agent", "gpt-4o", 1_000_000, 500_000, 200)          # $2.50 + $5.00
    s = ct.summary()
    assert s["committed_usd"] == pytest.approx(0.75 + 7.50)
    assert s["committed_usd"] == pytest.approx(sum(x["usd"] for x in s["steps"]), abs=1e-9)
    assert s["committed_tokens"] == 3_500_000
    assert s["total_usd"] == s["committed_usd"] and s["total_tokens"] == s["committed_tokens"]
    assert s["prices_as_of"] == "2026-01-15"


def test_cost_commit_is_idempotent_no_double_bill():
    ct = CostTracker()
    first = ct.record("s1", "A", "gpt-4o", 100_000, 50_000, 10)
    again = ct.record("s1", "A", "gpt-4o", 100_000, 50_000, 10)
    assert again is first
    assert ct.committed_usd == pytest.approx(first.usd)
    assert len(ct.steps) == 1


def test_attempt_ledger_records_failures_separately():
    ct = CostTracker()
    ct.record_attempt("s1", "A", "gpt-4o", 1, 10_000, 5_000, 50, "failed", "boom")
    ct.record_attempt("s1", "A", "gpt-4o", 2, 10_000, 5_000, 60, "completed")
    ct.record("s1", "A", "gpt-4o", 10_000, 5_000, 60)
    s = ct.summary()
    assert len(s["attempts"]) == 2
    assert s["attempt_usd"] == pytest.approx(2 * s["committed_usd"])
    assert s["committed_usd"] == pytest.approx(10_000 / 1e6 * 2.5 + 5_000 / 1e6 * 10.0)


def test_unknown_model_falls_back_to_free_tool_price():
    ct = CostTracker()
    e = ct.record("s", "A", "no-such-model", 1000, 1000, 1)
    assert e.usd == 0.0


# ------------------------------------------------------------------ store
def test_sqlite_store_roundtrip_and_persistence(tmp_path):
    path = tmp_path / "state.db"
    store = StateStore(path)
    store.create_run("r1", "wf", [{"id": "a"}])
    store.save_step("r1", "a", "completed", {"x": 1}, tokens=42, latency_ms=7, attempts=2)
    store.close()
    reopened = StateStore(path)
    cp = reopened.get("r1", "a")
    assert cp is not None and cp.status == "completed" and cp.output == {"x": 1} and cp.tokens == 42
    assert reopened.completed_steps("r1") == ["a"]
    assert reopened.get_run_meta("r1")["status"] == "created"
    assert reopened.list_runs()[0]["run_id"] == "r1"


def test_checkpoint_object_api_and_clear(tmp_path):
    store = StateStore(tmp_path / "s.db")
    store.save(Checkpoint(run_id="r", step_id="a", status="failed", error=None) if False else
               Checkpoint(run_id="r", step_id="a", status="failed"))
    assert store.get("r", "a").status == "failed"
    store.clear_run("r")
    assert store.get("r", "a") is None
    assert store.get_run_meta("r") is None


def test_event_log_monotonic_seq_and_replay_window():
    store = StateStore()
    assert store.append_event("r", {"type": "run_started", "ts": 1.0}) == 1
    assert store.append_event("r", {"type": "step_started", "step_id": "a", "ts": 2.0}) == 2
    assert store.append_event("r", {"type": "step_completed", "step_id": "a", "ts": 3.0}) == 3
    assert store.append_event("other", {"type": "run_started", "ts": 4.0}) == 1  # per-run seq
    missed = store.events_since("r", after_seq=1)
    assert [e["seq"] for e in missed] == [2, 3]
    assert [e["type"] for e in missed] == ["step_started", "step_completed"]
    assert store.events_since("r", after_seq=3) == []
    assert store.max_event_seq("r") == 3


def test_gate_consume_matrix():
    store = StateStore()
    store.create_run("r")
    row = store.get_or_create_gate("r", "g", "tok123", expires_at=None)
    assert row["token"] == "tok123" and row["status"] == "pending"
    again = store.get_or_create_gate("r", "g", "different", expires_at=None)
    assert again["token"] == "tok123"  # pending gate reused verbatim (restart-safe)
    assert store.consume_gate("r", "g", "wrong", "approve")["ok"] is False
    assert store.consume_gate("r", "g", "tok123", "approve", actor="dave")["ok"] is True
    replay = store.consume_gate("r", "g", "tok123", "approve")
    assert replay["ok"] is False and "already" in replay["reason"]


def test_gate_expiry_boundary():
    store = StateStore()
    store.get_or_create_gate("r", "g", "tok", expires_at=1000.0)
    res = store.consume_gate("r", "g", "tok", "approve", now=1000.0)
    assert res["ok"] is False and res["reason"] == "gate_expired"
    assert store.get_gate("r", "g")["status"] == "expired"


def test_audit_append_only_survives_clear(tmp_path):
    store = StateStore(tmp_path / "s.db")
    store.append_audit("r", "g", "alice", "approve", token_hash="t", payload_hash="p", payload={"k": 1})
    store.clear_run("r")
    rows = store.list_audit("r")
    assert len(rows) == 1 and rows[0]["decision"] == "approve" and rows[0]["actor"] == "alice"


def test_crash_kill_resume_subprocess(tmp_path):
    """Real process death (os._exit, no cleanup): committed checkpoints survive,
    the in-flight step is re-run exactly once by the resuming process."""
    db = tmp_path / "crash.db"
    counter = tmp_path / "counter.txt"
    script = textwrap.dedent(f"""
        import os, sys, time
        sys.path.insert(0, {str(ROOT)!r})
        from backend.engine.state_store import StateStore
        store = StateStore({str(db)!r})
        store.create_run("crashrun", "wf")
        store.save_step("crashrun", "ingest", "completed", {{"ok": "ingest"}}, tokens=10, latency_ms=5, attempts=1)
        store.save_step("crashrun", "audit", "completed", {{"ok": "audit"}}, tokens=10, latency_ms=5, attempts=1)
        # in-flight step recorded externally, then hard death — no flush/close path runs
        with open({str(counter)!r}, "a") as fh:
            fh.write("audit-started\\n")
        os._exit(3)
    """)
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 3  # hard exit, not a graceful shutdown

    reopened = StateStore(db)
    assert set(reopened.completed_steps("crashrun")) == {"ingest", "audit"}
    assert reopened.get("crashrun", "audit").output == {"ok": "audit"}

    # Resume in a fresh runner: completed steps replay (no re-execution),
    # only the never-committed join step executes.
    executed: list[str] = []
    import asyncio

    from backend.engine.cost_tracker import CostTracker
    from backend.engine.dag_runner import DAGNode, DAGRunner

    def fn(node, upstream):
        executed.append(node.id)
        return {"ok": node.id}

    nodes = [
        DAGNode(id="ingest", agent="R", task="i", latency_ms=1),
        DAGNode(id="audit", agent="A", task="a", depends_on=["ingest"], latency_ms=1),
        DAGNode(id="join", agent="J", task="j", depends_on=["audit"], latency_ms=1),
    ]
    runner = DAGRunner(nodes, step_fn=fn, state_store=reopened, cost_tracker=CostTracker(), run_id="crashrun")
    summary = asyncio.run(runner.resume())
    assert summary["status"] == "completed"
    assert executed == ["join"]
    assert summary["status_counts"] == {"completed": 3}
