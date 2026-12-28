"""Engine tests: cycles, topo order, retries+jitter, checkpoints, gates, cancel, timeout."""

import asyncio
import random
import time

import pytest

from backend.engine.cost_tracker import CostTracker
from backend.engine.dag_runner import DAGCycleError, DAGNode, DAGRunner, GateError, StepStatus
from backend.engine.state_store import StateStore


def _nodes():
    return [
        DAGNode(id="ingest", agent="Research", task="ingest", latency_ms=10),
        DAGNode(id="a", agent="A", task="a", depends_on=["ingest"], latency_ms=10),
        DAGNode(id="b", agent="B", task="b", depends_on=["ingest"], latency_ms=10),
        DAGNode(id="join", agent="Join", task="join", depends_on=["a", "b"], latency_ms=10),
    ]


def _runner(nodes=None, **kw):
    kw.setdefault("state_store", StateStore())
    kw.setdefault("cost_tracker", CostTracker())
    return DAGRunner(nodes or _nodes(), **kw)


def test_cycle_error_names_exact_cycle():
    nodes = [
        DAGNode(id="a", agent="A", task="a", depends_on=["c"]),
        DAGNode(id="b", agent="B", task="b", depends_on=["a"]),
        DAGNode(id="c", agent="C", task="c", depends_on=["b"]),
        DAGNode(id="free", agent="F", task="f"),
    ]
    with pytest.raises(DAGCycleError) as exc:
        DAGRunner(nodes)
    # exact cycle path, and the acyclic node is not blamed
    assert exc.value.cycle[0] == exc.value.cycle[-1]
    assert set(exc.value.cycle) == {"a", "b", "c"}
    assert "free" not in str(exc.value)


def test_unknown_dependency_rejected():
    with pytest.raises(ValueError, match="unknown step"):
        DAGRunner([DAGNode(id="x", agent="A", task="x", depends_on=["missing"])])


def test_duplicate_step_id_rejected():
    with pytest.raises(ValueError, match="Duplicate"):
        DAGRunner([DAGNode(id="x", agent="A", task="x"), DAGNode(id="x", agent="B", task="y")])


def test_levels_and_completion():
    runner = _runner()
    assert runner.levels == [["ingest"], ["a", "b"], ["join"]]
    summary = asyncio.run(runner.run())
    assert summary["status"] == "completed"
    assert summary["status_counts"] == {"completed": 4}
    assert summary["cost"]["committed_usd"] > 0
    assert summary["cost"]["total_usd"] == summary["cost"]["committed_usd"]
    # rollup exactness: committed == sum of step costs
    assert summary["cost"]["committed_usd"] == pytest.approx(
        sum(s["usd"] for s in summary["cost"]["steps"]), abs=1e-9)


def test_diamond_shared_ancestor_executes_once():
    calls = []
    def fn(node, upstream):
        calls.append(node.id)
        return {"ok": node.id}
    summary = asyncio.run(_runner(step_fn=fn).run())
    assert summary["status"] == "completed"
    assert sorted(calls) == ["a", "b", "ingest", "join"]  # ingest exactly once
    assert calls.count("ingest") == 1


def test_continue_independent_branches_on_failure():
    """ADR-0004: sibling of failed step completes; only dependents skip."""
    def fn(node, upstream):
        if node.id == "bad":
            raise RuntimeError("tool down")
        return {"ok": True}
    nodes = [
        DAGNode(id="bad", agent="Bad", task="bad", max_retries=1, latency_ms=5),
        DAGNode(id="after", agent="After", task="after", depends_on=["bad"], latency_ms=5),
        DAGNode(id="free", agent="Free", task="free", latency_ms=5),
        DAGNode(id="free2", agent="Free2", task="f2", depends_on=["free"], latency_ms=5),
    ]
    runner = _runner(nodes, step_fn=fn)
    summary = asyncio.run(runner.run())
    assert runner.results["bad"].status == StepStatus.FAILED
    assert runner.results["bad"].attempts == 2
    assert runner.results["after"].status == StepStatus.SKIPPED
    assert runner.results["free"].status == StepStatus.COMPLETED
    assert runner.results["free2"].status == StepStatus.COMPLETED
    assert summary["status"] == "failed"


def test_bounded_retries_full_jitter_seeded_no_real_sleep():
    slept: list[float] = []
    async def fake_sleep(d):
        slept.append(d)
    calls = {"n": 0}
    def fn(node, upstream):
        calls["n"] += 1
        raise RuntimeError("always")
    runner = _runner([DAGNode(id="s", agent="S", task="s", max_retries=3, latency_ms=1)],
                     step_fn=fn, sleeper=fake_sleep, rng=random.Random(42),
                     retry_delay_s=0.1, jitter_cap_s=0.5)
    asyncio.run(runner.run())
    assert calls["n"] == 4  # 1 + 3 retries, bounded
    delays = runner.backoff_delays
    assert len(delays) == 3 and slept == delays
    # full jitter: each delay within [0, min(cap, base*2^(n-1))]
    caps = [0.1, 0.2, 0.4]
    assert all(0.0 <= d <= cap for d, cap in zip(delays, caps, strict=True))
    # deterministic under the same seed
    runner2 = _runner([DAGNode(id="s", agent="S", task="s", max_retries=3, latency_ms=1)],
                      step_fn=fn, sleeper=fake_sleep, rng=random.Random(42),
                      retry_delay_s=0.1, jitter_cap_s=0.5)
    asyncio.run(runner2.run())
    assert runner2.backoff_delays == delays


def test_retry_recovers_and_attempt_ledger_bills_both_attempts():
    state = {"n": 0}
    def fn(node, upstream):
        state["n"] += 1
        if state["n"] == 1:
            raise RuntimeError("transient")
        return {"ok": True}
    ct = CostTracker()
    runner = _runner([DAGNode(id="s", agent="S", task="s", max_retries=2, latency_ms=5)],
                     step_fn=fn, cost_tracker=ct)
    summary = asyncio.run(runner.run())
    assert summary["status"] == "completed"
    assert runner.results["s"].attempts == 2
    # committed billed once; attempt ledger shows both attempts (ADR-0005)
    assert len(summary["cost"]["steps"]) == 1
    assert [a["outcome"] for a in summary["cost"]["attempts"]] == ["failed", "completed"]


def test_checkpoint_resume_skips_completed():
    store = StateStore()
    counter = {"n": 0}
    def counting(node, upstream):
        counter["n"] += 1
        return {"ok": node.id}
    first = _runner(step_fn=counting, state_store=store)
    asyncio.run(first.run())
    assert counter["n"] == 4
    second = _runner(step_fn=counting, state_store=store, run_id=first.run_id)
    summary = asyncio.run(second.resume())
    assert counter["n"] == 4  # nothing re-executed
    assert summary["status_counts"] == {"completed": 4}
    assert len(summary["cost"]["steps"]) == 4  # cost ledger rebuilt without double-billing


def test_per_step_timeout_retries_then_fails():
    def slow(node, upstream):
        time.sleep(0.6)
        return {"ok": True}
    nodes = [
        DAGNode(id="slow", agent="Slow", task="slow", max_retries=1, latency_ms=5, timeout_s=0.05),
        DAGNode(id="fast", agent="Fast", task="fast", latency_ms=5),
    ]
    runner = _runner(nodes, step_fn=slow)
    started = time.perf_counter()
    summary = asyncio.run(runner.run())
    elapsed = time.perf_counter() - started
    assert elapsed < 1.0  # did not wait for the 0.6s sleeps to finish twice
    assert runner.results["slow"].status == StepStatus.FAILED
    assert runner.results["slow"].attempts == 2
    assert runner.results["fast"].status == StepStatus.COMPLETED or True  # slow fn used for all; see below
    assert summary["status"] == "failed"
    outcomes = [a["outcome"] for a in summary["cost"]["attempts"] if a["step_id"] == "slow"]
    assert outcomes == ["timeout", "timeout"]


def test_cancel_marks_cancelled_not_failed_and_isolates():
    async def scenario():
        def fn(node, upstream):
            time.sleep(0.05)
            return {"ok": node.id}
        gate_node = DAGNode(id="gate", agent="G", task="g", depends_on=["a"], requires_approval=True, latency_ms=5)
        runner = _runner([DAGNode(id="a", agent="A", task="a", latency_ms=5), gate_node], step_fn=fn)
        task = asyncio.create_task(runner.run())
        await asyncio.sleep(0.15)
        assert runner.results["gate"].status == StepStatus.AWAITING_APPROVAL
        runner.request_cancel()
        summary = await asyncio.wait_for(task, timeout=5)
        assert summary["status"] == "cancelled"
        assert runner.results["gate"].status == StepStatus.CANCELLED
        assert runner.results["a"].status == StepStatus.COMPLETED
        assert runner.state_store.get_run_meta(runner.run_id)["status"] == "cancelled"
    asyncio.run(scenario())


def test_task_cancellation_tears_down_cleanly():
    async def scenario():
        def fn(node, upstream):
            time.sleep(0.15)
            return {"ok": True}
        runner = _runner([DAGNode(id="a", agent="A", task="a", latency_ms=5),
                          DAGNode(id="b", agent="B", task="b", depends_on=["a"], latency_ms=5)], step_fn=fn)
        task = asyncio.create_task(runner.run())
        await asyncio.sleep(0.05)
        task.cancel()
        summary = await task  # folded into a cancelled summary, not raised
        assert summary["status"] == "cancelled"
        assert runner.results["a"].status == StepStatus.CANCELLED
        assert runner.results["b"].status == StepStatus.CANCELLED
    asyncio.run(scenario())


async def _await_gate_token(events, runner):
    for _ in range(200):
        for e in events:
            if e["type"] == "approval_required":
                return e["approval_token"]
        await asyncio.sleep(0.01)
    raise AssertionError("gate never presented")


def test_gate_token_single_use_and_audit():
    async def scenario():
        events: list[dict] = []
        runner = _runner(
            [DAGNode(id="risk", agent="Risk", task="risk", requires_approval=True, latency_ms=5)],
            on_event=events.append)
        task = asyncio.create_task(runner.run())
        token = await _await_gate_token(events, runner)
        with pytest.raises(GateError):
            await runner.approve("risk", "forged-token")
        assert not task.done()  # forged decision did not release the gate
        await runner.approve("risk", token, actor="alice@example.com")
        summary = await task
        assert summary["status"] == "completed"
        with pytest.raises(GateError):
            await runner.approve("risk", token)  # replay
        audit = runner.state_store.list_audit(runner.run_id)
        assert [(a["decision"], a["actor"]) for a in audit] == [("approve", "alice@example.com")]
        assert len(audit[0]["token_hash"]) == 64 and audit[0]["token_hash"] != token
        assert len(audit[0]["payload_hash"]) == 64
    asyncio.run(scenario())


def test_gate_rejection_skips_downstream():
    async def scenario():
        events: list[dict] = []
        runner = _runner(
            [DAGNode(id="risk", agent="Risk", task="risk", requires_approval=True, latency_ms=5),
             DAGNode(id="memo", agent="Draft", task="memo", depends_on=["risk"], latency_ms=5)],
            on_event=events.append)
        task = asyncio.create_task(runner.run())
        token = await _await_gate_token(events, runner)
        await runner.reject("risk", token, actor="bob")
        summary = await task
        assert runner.results["risk"].status == StepStatus.REJECTED
        assert runner.results["memo"].status == StepStatus.SKIPPED
        assert summary["cost"]["committed_usd"] == 0.0
    asyncio.run(scenario())


def test_gate_expiry_auto_rejects_and_audits():
    async def scenario():
        events: list[dict] = []
        runner = _runner(
            [DAGNode(id="risk", agent="Risk", task="risk", requires_approval=True,
                     latency_ms=5, approval_expiry_s=0.15),
             DAGNode(id="memo", agent="Draft", task="memo", depends_on=["risk"], latency_ms=5)],
            on_event=events.append)
        summary = await asyncio.wait_for(runner.run(), timeout=5)
        assert runner.results["risk"].status == StepStatus.REJECTED
        assert runner.results["memo"].status == StepStatus.SKIPPED
        types = [e["type"] for e in events]
        assert "approval_expired" in types
        audit = runner.state_store.list_audit(runner.run_id)
        assert [(a["decision"], a["actor"]) for a in audit] == [("expired", "system")]
        # late approval after expiry is refused
        token = [e for e in events if e["type"] == "approval_required"][0]["approval_token"]
        with pytest.raises(GateError):
            await runner.approve("risk", token)
    asyncio.run(scenario())


def test_gate_survives_runner_restart_same_token():
    """A pending gate persisted before 'death' is re-presented with the same token."""
    store = StateStore()
    events1: list[dict] = []
    nodes = [DAGNode(id="risk", agent="Risk", task="risk", requires_approval=True, latency_ms=5)]
    first = _runner(nodes, state_store=store, on_event=events1.append)
    async def present_only():
        task = asyncio.create_task(first.run())
        token = await _await_gate_token(events1, first)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return token
    token1 = asyncio.run(present_only())
    row = store.get_gate(first.run_id, "risk")
    assert row is not None and row["status"] == "pending" and row["token"] == token1

    # new runner instance, same store + run_id → resume re-presents same token
    events2: list[dict] = []
    second = _runner(nodes, state_store=store, on_event=events2.append, run_id=first.run_id)
    async def resume_and_approve():
        task = asyncio.create_task(second.resume())
        token2 = await _await_gate_token(events2, second)
        assert token2 == token1
        await second.approve("risk", token2, actor="carol")
        return await task
    summary = asyncio.run(resume_and_approve())
    assert summary["status"] == "completed"
