"""Unit tests: DAG cycle detection, retry bounds, checkpoint/resume, cost accounting."""

import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.engine.cost_tracker import CostTracker
from backend.engine.dag_runner import DAGCycleError, DAGNode, DAGRunner, StepStatus
from backend.engine.state_store import StateStore


def _diligence_nodes():
    return [
        DAGNode(id="ingest", agent="Research", task="ingest", latency_ms=10),
        DAGNode(id="a", agent="A", task="a", depends_on=["ingest"], latency_ms=10),
        DAGNode(id="b", agent="B", task="b", depends_on=["ingest"], latency_ms=10),
        DAGNode(id="join", agent="Join", task="join", depends_on=["a", "b"], latency_ms=10),
    ]


def test_cycle_detection():
    nodes = [
        DAGNode(id="x", agent="A", task="x", depends_on=["y"]),
        DAGNode(id="y", agent="B", task="y", depends_on=["x"]),
    ]
    with pytest.raises(DAGCycleError):
        DAGRunner(nodes)


def test_unknown_dependency_rejected():
    with pytest.raises(ValueError):
        DAGRunner([DAGNode(id="x", agent="A", task="x", depends_on=["missing"])])


def test_parallel_levels_complete_all_steps():
    runner = DAGRunner(_diligence_nodes(), state_store=StateStore(), cost_tracker=CostTracker())
    assert runner.levels == [["ingest"], ["a", "b"], ["join"]]
    summary = asyncio.run(runner.run())
    assert summary["status"] == "completed"
    assert summary["status_counts"] == {"completed": 4}
    assert summary["cost"]["total_tokens"] > 0
    assert summary["cost"]["total_usd"] > 0


def test_bounded_retries_then_failure_and_skip_downstream():
    calls = {"n": 0}

    def flaky(node, upstream):
        calls["n"] += 1
        raise RuntimeError("tool unavailable")

    nodes = [
        DAGNode(id="bad", agent="Bad", task="bad", max_retries=2, latency_ms=5),
        DAGNode(id="after", agent="After", task="after", depends_on=["bad"], latency_ms=5),
        DAGNode(id="free", agent="Free", task="free", latency_ms=5),
    ]

    def fn(node, upstream):
        if node.id == "bad":
            return flaky(node, upstream)
        return {"ok": True}

    runner = DAGRunner(nodes, step_fn=fn, state_store=StateStore(), cost_tracker=CostTracker())
    summary = asyncio.run(runner.run())
    assert runner.results["bad"].status == StepStatus.FAILED
    assert runner.results["bad"].attempts == 3  # 1 initial + 2 retries (bounded)
    assert runner.results["after"].status == StepStatus.SKIPPED
    assert runner.results["free"].status == StepStatus.COMPLETED  # independent branch unaffected
    assert summary["status"] == "failed"


def test_retry_recovers_on_second_attempt():
    state = {"n": 0}

    def fn(node, upstream):
        state["n"] += 1
        if state["n"] == 1:
            raise RuntimeError("transient")
        return {"ok": True}

    runner = DAGRunner([DAGNode(id="s", agent="S", task="s", max_retries=2, latency_ms=5)],
                       step_fn=fn, state_store=StateStore(), cost_tracker=CostTracker())
    summary = asyncio.run(runner.run())
    assert summary["status"] == "completed"
    assert runner.results["s"].attempts == 2


def test_checkpoint_resume_skips_completed_steps():
    store = StateStore()
    nodes = _diligence_nodes()
    counter = {"n": 0}

    def counting(node, upstream):
        counter["n"] += 1
        return {"ok": node.id}

    first = DAGRunner(nodes, step_fn=counting, state_store=store, cost_tracker=CostTracker())
    asyncio.run(first.run())
    executed_first = counter["n"]
    assert executed_first == 4
    assert set(store.completed_steps(first.run_id)) == {"ingest", "a", "b", "join"}

    # Second runner sharing the same store+run_id resumes without re-executing.
    second = DAGRunner(nodes, step_fn=counting, state_store=store, cost_tracker=CostTracker())
    second.run_id = first.run_id
    summary = asyncio.run(second.resume())
    assert counter["n"] == executed_first  # nothing re-executed
    assert summary["status_counts"] == {"completed": 4}


def test_cost_tracker_math():
    ct = CostTracker()
    entry = ct.record("s1", "Agent", "gpt-4o-mini", 1_000_000, 1_000_000, 100)
    # gpt-4o-mini: $0.15 in + $0.60 out per 1M
    assert entry.usd == pytest.approx(0.75)
    assert ct.total_tokens == 2_000_000
    assert ct.total_usd == pytest.approx(0.75)
    assert ct.avg_latency_ms == 100


def test_approval_gate_blocks_until_approved():
    async def scenario():
        runner = DAGRunner(
            [DAGNode(id="risk", agent="Risk", task="risk", requires_approval=True, latency_ms=5)],
            state_store=StateStore(), cost_tracker=CostTracker(),
        )
        task = asyncio.create_task(runner.run())
        await asyncio.sleep(0.1)
        assert runner.results["risk"].status == StepStatus.AWAITING_APPROVAL
        assert not task.done()
        await runner.approve()
        summary = await task
        assert summary["status"] == "completed"
        assert runner.results["risk"].status == StepStatus.COMPLETED

    asyncio.run(scenario())


def test_approval_rejection_skips_downstream():
    async def scenario():
        runner = DAGRunner(
            [
                DAGNode(id="risk", agent="Risk", task="risk", requires_approval=True, latency_ms=5),
                DAGNode(id="memo", agent="Draft", task="memo", depends_on=["risk"], latency_ms=5),
            ],
            state_store=StateStore(), cost_tracker=CostTracker(),
        )
        task = asyncio.create_task(runner.run())
        await asyncio.sleep(0.1)
        await runner.reject()
        summary = await task
        assert runner.results["risk"].status == StepStatus.REJECTED
        assert runner.results["memo"].status == StepStatus.SKIPPED
        assert summary["status_counts"].get("completed", 0) == 0

    asyncio.run(scenario())
