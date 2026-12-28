"""Isolation (20 concurrent runs) + Hypothesis topological invariants."""

import asyncio
import random
import threading
import time

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from backend.engine.cost_tracker import CostTracker
from backend.engine.dag_runner import DAGCycleError, DAGNode, DAGRunner
from backend.engine.state_store import StateStore


def _shape_nodes(rng: random.Random, n: int, prefix: str) -> list[DAGNode]:
    """Random DAG: node i may depend on any earlier node (guaranteed acyclic)."""
    nodes: list[DAGNode] = []
    for i in range(n):
        deps = [f"{prefix}{j}" for j in range(i) if rng.random() < 0.35]
        nodes.append(DAGNode(id=f"{prefix}{i}", agent=f"A{i}", task=f"t{i}",
                             depends_on=deps, latency_ms=2,
                             approx_input_tokens=100 * (i + 1), approx_output_tokens=50))
    return nodes


def test_twenty_concurrent_runs_isolated():
    """20 simultaneous runs over overlapping shapes: no cross-run leakage of
    checkpoints, results or cost (each run owns its store rows + tracker)."""
    store = StateStore()
    executed: dict[str, list[str]] = {}
    lock = threading.Lock()

    def make_fn(run_tag):
        def fn(node, upstream):
            time.sleep(0.002)
            with lock:
                executed.setdefault(run_tag, []).append(node.id)
            # upstream outputs must belong to THIS run's graph
            for dep in node.depends_on:
                assert upstream.get(dep, {}).get("run") == run_tag
            return {"run": run_tag, "id": node.id}
        return fn

    runners = []
    expected_cost: dict[str, float] = {}
    for k in range(20):
        rng = random.Random(1000 + k)
        nodes = _shape_nodes(rng, n=6, prefix=f"s{k}_")
        ct = CostTracker()
        runner = DAGRunner(nodes, step_fn=make_fn(f"run{k}"), state_store=store,
                           cost_tracker=ct, workflow_id=f"wf{k}")
        # tag outputs by run via closure over runner id after creation
        runners.append(runner)
        expected_cost[runner.run_id] = round(
            sum((nd.approx_input_tokens / 1e6) * 0.15 + (nd.approx_output_tokens / 1e6) * 0.6
                for nd in nodes), 6)

    # patch step fns to tag with each runner's own run_id
    for k, runner in enumerate(runners):
        tag = runner.run_id
        def fn(node, upstream, tag=tag):
            time.sleep(0.002)
            for dep in node.depends_on:
                assert upstream.get(dep, {}).get("run") == tag, (dep, upstream)
            return {"run": tag, "id": node.id}
        runner._step_fn = fn  # test-only seam

    async def go():
        return await asyncio.gather(*(r.run() for r in runners))
    summaries = asyncio.run(go())
    assert len(summaries) == 20
    for runner, summary in zip(runners, summaries, strict=True):
        assert summary["run_id"] == runner.run_id
        assert summary["status"] == "completed", summary["status_counts"]
        assert summary["cost"]["committed_usd"] == expected_cost[runner.run_id]
        cps = store.run_checkpoints(runner.run_id)
        assert len(cps) == 6
        assert {c["step_id"] for c in cps} == set(runner.nodes)
        for c in cps:
            assert c["output"]["run"] == runner.run_id  # no foreign outputs
    assert len({s["run_id"] for s in summaries}) == 20
    assert len(store.list_runs(limit=50)) == 20


# --------------------------------------------------------- Hypothesis DAGs
node_ids = st.sampled_from([f"n{i}" for i in range(8)])


@st.composite
def random_dags(draw):
    n = draw(st.integers(min_value=1, max_value=8))
    ids = [f"n{i}" for i in range(n)]
    nodes = []
    for i, sid in enumerate(ids):
        # deps only on earlier ids → acyclic by construction
        deps = draw(st.lists(st.sampled_from(ids[:i]) if i else st.sampled_from(["n0"]),
                             min_size=0, max_size=min(3, i), unique=True)) if i else []
        nodes.append(DAGNode(id=sid, agent="A", task=sid, depends_on=list(deps), latency_ms=1))
    return nodes


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(dags=random_dags())
def test_hypothesis_topological_invariants(dags):
    """A step never starts before all parents committed; ancestors run once."""
    started: list[str] = []
    committed: set[str] = set()
    lock = threading.Lock()

    def fn(node, upstream):
        with lock:
            # every parent already committed (in this run) before we start
            for dep in node.depends_on:
                assert dep in committed, f"{node.id} started before {dep} committed"
            started.append(node.id)
        committed.add(node.id)
        return {"id": node.id}

    runner = DAGRunner(dags, step_fn=fn, state_store=StateStore(), cost_tracker=CostTracker())
    summary = asyncio.run(runner.run())
    assert summary["status"] == "completed"
    assert len(started) == len(dags) == len(set(started))  # each exactly once
    # levels respect dependencies
    level_of = {sid: li for li, lvl in enumerate(runner.levels) for sid in lvl}
    for node in dags:
        for dep in node.depends_on:
            assert level_of[dep] < level_of[node.id]


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(extra_edges=st.lists(st.tuples(st.integers(min_value=0, max_value=3),
                                      st.integers(min_value=0, max_value=3)), max_size=6))
def test_hypothesis_cycles_rejected_with_path(extra_edges):
    """Any graph containing a back-edge that closes a cycle is rejected naming it."""
    ids = [f"n{i}" for i in range(4)]
    deps: dict[str, set[str]] = {sid: set() for sid in ids}
    # chain guarantees a Hamiltonian path n3->n2->n1->n0 in depends_on terms:
    # n1 dep n0, n2 dep n1, n3 dep n2; plus random extra edges among ids.
    deps["n1"].add("n0"); deps["n2"].add("n1"); deps["n3"].add("n2")
    for a, b in extra_edges:
        deps[ids[a]].add(ids[b])
    nodes = [DAGNode(id=sid, agent="A", task=sid, depends_on=sorted(deps[sid]), latency_ms=1)
             for sid in ids]
    # compute expected cyclicity independently: a cycle exists iff some node
    # reaches itself through at least one depends_on edge (BFS from its deps).
    def reaches_self(start):
        stack = list(deps[start])
        seen: set[str] = set()
        while stack:
            cur = stack.pop()
            if cur == start:
                return True
            if cur not in seen:
                seen.add(cur)
                stack.extend(deps[cur])
        return False
    has_cycle = any(reaches_self(sid) for sid in ids)
    if has_cycle:
        try:
            DAGRunner(nodes)
        except DAGCycleError as exc:
            assert exc.cycle[0] == exc.cycle[-1] and len(exc.cycle) >= 2
            return
        raise AssertionError("cyclic graph was accepted")
    runner = DAGRunner(nodes)  # acyclic extra edges: must validate cleanly
    assert sum(len(l) for l in runner.levels) == 4
