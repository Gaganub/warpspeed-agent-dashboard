"""Topological parallel DAG execution — control-plane semantics.

* **Scheduling:** Kahn levels; every ready step in a level runs concurrently
  (`asyncio.gather(return_exceptions=True)` per level — ADR-0004: siblings are
  isolated, only dependents of a failure are skipped). Workers are sync
  callables run in a ThreadPoolExecutor; only the event loop mutates run
  state (AUDIT G8).
* **Cycles:** DFS extraction — the error names the actual cycle (G6).
* **Retries:** bounded per step, **full-jitter** exponential backoff
  (`delay ~ U(0, min(cap, base·2^(n-1)))`), injectable RNG + sleeper so tests
  are seeded-deterministic with zero real sleeps (G10).
* **Timeouts:** per-attempt `timeout_s` via `asyncio.wait_for`. A timed-out
  attempt counts as a failed attempt and is retried; the underlying thread is
  abandoned (cancelled at pool teardown) — documented, not hidden.
* **Cancellation:** `request_cancel()` (flag) or task cancellation both tear
  down cleanly: unfinished steps → `cancelled` (never `failed`), run summary
  status `cancelled`, no orphaned pool workers (G4).
* **Approval gates (ADR-0002):** per-step single-use token persisted in the
  StateStore before awaiting; expiry auto-rejects; every decision is
  audit-logged with token + payload hashes. A gate created before a process
  death is re-emitted with the same token on `resume()`.
* **Checkpointing:** every terminal step state is committed to SQLite (WAL)
  before the run advances — a crash loses at most the in-flight step, which
  is re-run at most once on resume.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import secrets
import time
import uuid
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .cost_tracker import CostTracker
from .state_store import StateStore

LOGGER = logging.getLogger("warpspeed.dag_runner")


class DAGCycleError(ValueError):
    """Raised when the workflow graph contains a dependency cycle."""

    def __init__(self, cycle: list[str]) -> None:
        self.cycle = cycle
        super().__init__(f"Dependency cycle detected: {' -> '.join(cycle)}")


class GateError(ValueError):
    """Raised when an approval decision is invalid (bad/stale/expired token)."""


class StepStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    AWAITING_APPROVAL = "awaiting_approval"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


@dataclass
class DAGNode:
    id: str
    agent: str
    task: str
    depends_on: list[str] = field(default_factory=list)
    model: str = "gpt-4o-mini"
    requires_approval: bool = False
    max_retries: int = 2
    approx_input_tokens: int = 1200
    approx_output_tokens: int = 600
    latency_ms: int = 900
    timeout_s: float | None = None  # per-attempt timeout; None = runner default
    approval_expiry_s: float | None = None  # gate TTL; None = no expiry

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "agent": self.agent, "task": self.task,
            "depends_on": list(self.depends_on), "model": self.model,
            "requires_approval": self.requires_approval,
            "max_retries": self.max_retries, "timeout_s": self.timeout_s,
            "approval_expiry_s": self.approval_expiry_s,
            "approx_input_tokens": self.approx_input_tokens,
            "approx_output_tokens": self.approx_output_tokens,
            "latency_ms": self.latency_ms,
        }


@dataclass
class StepResult:
    step_id: str
    status: StepStatus
    output: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    attempts: int = 0
    latency_ms: int = 0
    tokens: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id, "status": self.status.value,
            "output": self.output, "error": self.error,
            "attempts": self.attempts, "latency_ms": self.latency_ms,
            "tokens": self.tokens,
        }


StepFn = Callable[[DAGNode, dict[str, Any]], dict[str, Any]]
Sleeper = Callable[[float], Awaitable[None]]


def _default_step_fn(node: DAGNode, upstream: dict[str, Any]) -> dict[str, Any]:
    """Simulated agent step (demo): sleeps the declared latency, returns a payload."""
    time.sleep(node.latency_ms / 1000.0)
    return {
        "summary": f"[{node.agent}] {node.task.split('.')[0]} — completed against {len(upstream)} upstream artifact(s).",
        "artifacts": [f"{node.id}/report.md"],
        "confidence": 0.94,
    }


def _find_cycle(nodes: dict[str, DAGNode]) -> list[str] | None:
    """DFS over depends_on edges; returns [a, b, …, a] or None."""
    WHITE, GREY, BLACK = 0, 1, 2
    color = {sid: WHITE for sid in nodes}
    stack: list[str] = []

    def visit(sid: str) -> list[str] | None:
        color[sid] = GREY
        stack.append(sid)
        for dep in nodes[sid].depends_on:
            if dep not in nodes:
                continue
            if color[dep] == GREY:
                idx = stack.index(dep)
                return stack[idx:] + [dep]
            if color[dep] == WHITE:
                found = visit(dep)
                if found:
                    return found
        stack.pop()
        color[sid] = BLACK
        return None

    for sid in nodes:
        if color[sid] == WHITE:
            found = visit(sid)
            if found:
                return found
    return None


@dataclass
class _Gate:
    step_id: str
    token: str
    expires_at: float | None
    event: asyncio.Event = field(default_factory=asyncio.Event)
    decision: str | None = None  # approve | reject | expired | cancelled


class DAGRunner:
    def __init__(
        self,
        nodes: list[DAGNode],
        step_fn: StepFn | None = None,
        state_store: StateStore | None = None,
        cost_tracker: CostTracker | None = None,
        max_workers: int = 8,
        retry_delay_s: float = 0.05,
        jitter_cap_s: float = 1.0,
        default_step_timeout_s: float | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
        rng: random.Random | None = None,
        sleeper: Sleeper | None = None,
        run_id: str | None = None,
        workflow_id: str = "",
    ) -> None:
        self.nodes: dict[str, DAGNode] = {}
        for n in nodes:
            if n.id in self.nodes:
                raise ValueError(f"Duplicate step id: {n.id}")
            self.nodes[n.id] = n
        self._step_fn: StepFn = step_fn or _default_step_fn
        self.state_store = state_store or StateStore()
        self.cost_tracker = cost_tracker or CostTracker()
        self.max_workers = max_workers
        self.retry_delay_s = retry_delay_s
        self.jitter_cap_s = jitter_cap_s
        self.default_step_timeout_s = default_step_timeout_s
        self.on_event = on_event
        self._rng = rng or random.Random()
        self._sleeper: Sleeper = sleeper or asyncio.sleep
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self.workflow_id = workflow_id
        self.results: dict[str, StepResult] = {}
        self._gates: dict[str, _Gate] = {}
        self._cancel_event = asyncio.Event()
        self._backoff_log: list[float] = []
        self._validate()

    # ------------------------------------------------------------------
    def _validate(self) -> None:
        for node in self.nodes.values():
            for dep in node.depends_on:
                if dep not in self.nodes:
                    raise ValueError(f"Step '{node.id}' depends on unknown step '{dep}'")
        cycle = _find_cycle(self.nodes)
        if cycle:
            raise DAGCycleError(cycle)
        indegree = {sid: len(n.depends_on) for sid, n in self.nodes.items()}
        dependents: dict[str, list[str]] = {sid: [] for sid in self.nodes}
        for sid, n in self.nodes.items():
            for dep in n.depends_on:
                dependents[dep].append(sid)
        queue = [sid for sid, d in indegree.items() if d == 0]
        levels: list[list[str]] = []
        indeg = dict(indegree)
        while queue:
            level, queue = queue, []
            levels.append(level)
            for sid in level:
                for nxt in dependents[sid]:
                    indeg[nxt] -= 1
                    if indeg[nxt] == 0:
                        queue.append(nxt)
        self._levels = levels
        self._dependents = dependents

    @property
    def levels(self) -> list[list[str]]:
        return [list(lvl) for lvl in self._levels]

    @property
    def backoff_delays(self) -> list[float]:
        """Full-jitter delays actually slept (assertable in seeded tests)."""
        return list(self._backoff_log)

    def _emit(self, event: dict[str, Any]) -> None:
        full: dict[str, Any] = {"run_id": self.run_id, "ts": time.time(), **event}
        LOGGER.info(full["type"], extra={"run_id": self.run_id, "step_id": full.get("step_id", "")})
        if self.on_event:
            try:
                self.on_event(full)
            except Exception:  # observability must never break execution
                LOGGER.exception("on_event callback failed", extra={"run_id": self.run_id, "step_id": ""})

    # ------------------------------------------------------------------
    # Cancellation
    # ------------------------------------------------------------------
    def request_cancel(self) -> None:
        """Flag-based cancel: wakes gates, stops new attempts, tears down."""
        self._cancel_event.set()
        for gate in self._gates.values():
            gate.event.set()

    @property
    def cancel_requested(self) -> bool:
        return self._cancel_event.is_set()

    # ------------------------------------------------------------------
    # Human-in-the-loop gates (ADR-0002)
    # ------------------------------------------------------------------
    def _audit_gate(self, step_id: str, actor: str, decision: str, token: str,
                    payload: dict[str, Any]) -> None:
        self.state_store.append_audit(
            self.run_id, step_id, actor, decision,
            token_hash=hashlib.sha256(token.encode()).hexdigest() if token else "",
            payload_hash=hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
            payload=payload,
        )

    async def decide_gate(self, step_id: str, token: str, decision: str, actor: str = "operator") -> None:
        """Consume a gate with its single-use token. Raises GateError if invalid."""
        if decision not in ("approve", "reject"):
            raise GateError(f"unknown decision '{decision}'")
        node = self.nodes[step_id]
        payload = {"step_id": step_id, "agent": node.agent, "task": node.task,
                   "depends_on": node.depends_on, "model": node.model}
        result = self.state_store.consume_gate(self.run_id, step_id, token, decision, actor)
        if not result["ok"]:
            raise GateError(str(result["reason"]))
        self._audit_gate(step_id, actor, decision, token, payload)
        gate = self._gates.get(step_id)
        if gate is not None:
            gate.decision = decision
            gate.event.set()
        self._emit({"type": "approval_applied", "step_id": step_id, "decision": decision, "actor": actor})

    async def approve(self, step_id: str, token: str, actor: str = "operator") -> None:
        await self.decide_gate(step_id, token, "approve", actor)

    async def reject(self, step_id: str, token: str, actor: str = "operator") -> None:
        await self.decide_gate(step_id, token, "reject", actor)

    async def _wait_gate(self, node: DAGNode) -> str:
        """Present (or re-present after restart) a gate; returns the decision."""
        # A decision recorded while no runner was live (e.g. operator decided
        # after a restart, before resume) is honoured without re-presenting.
        prior = self.state_store.get_gate(self.run_id, node.id)
        if prior is not None and prior["status"] == "decided":
            decided = str(prior["decision"])
            self._emit({"type": "approval_granted" if decided == "approve" else "step_rejected",
                        "step_id": node.id, "decision": decided, "resumed_decision": True})
            return "approve" if decided == "approve" else "reject"
        expiry = node.approval_expiry_s
        expires_at = (time.time() + expiry) if expiry is not None else None
        row = self.state_store.get_or_create_gate(
            self.run_id, node.id, secrets.token_urlsafe(24), expires_at)
        if row["expires_at"] is not None and expiry is None:
            expires_at = float(row["expires_at"])
        gate = _Gate(step_id=node.id, token=str(row["token"]),
                     expires_at=float(row["expires_at"]) if row["expires_at"] else None)
        self._gates[node.id] = gate
        payload = {"step_id": node.id, "agent": node.agent, "task": node.task,
                   "depends_on": node.depends_on, "model": node.model}
        self.results[node.id] = StepResult(node.id, StepStatus.AWAITING_APPROVAL)
        self.state_store.set_run_status(self.run_id, "awaiting_approval")
        self._emit({"type": "approval_required", "step_id": node.id, "agent": node.agent,
                    "task": node.task, "model": node.model,
                    "est_tokens": node.approx_input_tokens + node.approx_output_tokens,
                    "approval_token": gate.token, "expires_at": gate.expires_at,
                    "payload": payload})
        try:
            timeout: float | None = None
            if gate.expires_at is not None:
                timeout = max(0.0, gate.expires_at - time.time())
            await asyncio.wait_for(gate.event.wait(), timeout=timeout)
        except TimeoutError:
            if self.state_store.expire_gate(self.run_id, node.id):
                self._audit_gate(node.id, "system", "expired", gate.token, payload)
            gate.decision = "expired"
            self._emit({"type": "approval_expired", "step_id": node.id})
            return "expired"
        if self.cancel_requested:
            return "cancelled"
        return gate.decision or "reject"

    # ------------------------------------------------------------------
    # Step execution (event-loop side only mutates state)
    # ------------------------------------------------------------------
    def _jitter_delay(self, attempt: int) -> float:
        cap = min(self.jitter_cap_s, self.retry_delay_s * (2 ** (attempt - 1)))
        return self._rng.uniform(0.0, cap) if cap > 0 else 0.0

    async def _run_step(self, node: DAGNode, upstream: dict[str, Any],
                        executor: ThreadPoolExecutor) -> StepResult:
        loop = asyncio.get_running_loop()
        timeout = node.timeout_s if node.timeout_s is not None else self.default_step_timeout_s
        started = time.perf_counter()
        last_error = "unknown error"
        attempts_made = 0
        for attempt in range(1, node.max_retries + 2):
            if self.cancel_requested:
                break
            attempts_made = attempt
            self._emit({"type": "step_started", "step_id": node.id, "agent": node.agent, "attempt": attempt})
            attempt_started = time.perf_counter()
            outcome = "completed"
            error = ""
            try:
                fut = loop.run_in_executor(executor, self._step_fn, node, upstream)
                output = await asyncio.wait_for(asyncio.shield(fut), timeout=timeout)
            except TimeoutError:
                outcome, error = "timeout", f"step timed out after {timeout}s"
                output = {}
            except asyncio.CancelledError:
                self.cost_tracker.record_attempt(
                    node.id, node.agent, node.model, attempt,
                    node.approx_input_tokens, node.approx_output_tokens,
                    int((time.perf_counter() - attempt_started) * 1000), "cancelled", "cancelled")
                raise
            except Exception as exc:  # tool failure → bounded retry
                outcome, error = "failed", str(exc)
                output = {}
            latency_attempt = int((time.perf_counter() - attempt_started) * 1000)
            self.cost_tracker.record_attempt(
                node.id, node.agent, node.model, attempt,
                node.approx_input_tokens, node.approx_output_tokens,
                latency_attempt, outcome, error)
            if outcome == "completed":
                latency_ms = int((time.perf_counter() - started) * 1000)
                tokens = node.approx_input_tokens + node.approx_output_tokens
                self.cost_tracker.record(node.id, node.agent, node.model,
                                         node.approx_input_tokens, node.approx_output_tokens, latency_ms)
                self.state_store.save_step(self.run_id, node.id, "completed", output, tokens, latency_ms, attempt)
                result = StepResult(node.id, StepStatus.COMPLETED, output=output,
                                    attempts=attempt, latency_ms=latency_ms, tokens=tokens)
                self.results[node.id] = result
                self._emit({"type": "step_completed", "step_id": node.id, "agent": node.agent,
                            "latency_ms": latency_ms, "tokens": tokens, "attempts": attempt,
                            "output": output})
                return result
            last_error = error
            self._emit({"type": "step_retry" if attempt <= node.max_retries else "step_failed",
                        "step_id": node.id, "agent": node.agent, "attempt": attempt,
                        "outcome": outcome, "error": error})
            if attempt <= node.max_retries and not self.cancel_requested:
                delay = self._jitter_delay(attempt)
                self._backoff_log.append(delay)
                await self._sleeper(delay)
        latency_ms = int((time.perf_counter() - started) * 1000)
        if self.cancel_requested:
            self.state_store.save_step(self.run_id, node.id, "cancelled", {}, 0, latency_ms, attempts_made)
            result = StepResult(node.id, StepStatus.CANCELLED, error="run cancelled",
                                attempts=attempts_made, latency_ms=latency_ms)
        else:
            self.state_store.save_step(self.run_id, node.id, "failed", {}, 0, latency_ms, attempts_made)
            result = StepResult(node.id, StepStatus.FAILED, error=last_error,
                                attempts=attempts_made, latency_ms=latency_ms)
        self.results[node.id] = result
        return result

    async def _run_level(self, level: list[str], outputs: dict[str, Any]) -> None:
        runnable: list[str] = []
        for sid in level:
            node = self.nodes[sid]
            if self.cancel_requested:
                self.results[sid] = StepResult(sid, StepStatus.CANCELLED, error="run cancelled")
                self.state_store.save_step(self.run_id, sid, "cancelled", {}, 0, 0, 0)
                self._emit({"type": "step_cancelled", "step_id": sid})
                continue
            upstream_statuses = [self.results[d].status for d in node.depends_on]
            if any(s != StepStatus.COMPLETED for s in upstream_statuses):
                self.results[sid] = StepResult(sid, StepStatus.SKIPPED, error="upstream_not_completed")
                self.state_store.save_step(self.run_id, sid, "skipped", {}, 0, 0, 0)
                self._emit({"type": "step_skipped", "step_id": sid, "reason": "upstream_not_completed"})
            elif self.state_store.is_completed(self.run_id, sid):
                cp = self.state_store.get(self.run_id, sid)
                self.results[sid] = StepResult(
                    sid, StepStatus.COMPLETED, output=cp.output if cp else {},
                    attempts=cp.attempts if cp else 1, latency_ms=cp.latency_ms if cp else 0,
                    tokens=cp.tokens if cp else 0)
                outputs[sid] = cp.output if cp else {}
                self._emit({"type": "step_checkpoint_replayed", "step_id": sid})
            else:
                runnable.append(sid)

        # Approval gates pause this level (presented sequentially per level).
        for sid in list(runnable):
            if self.cancel_requested:
                break
            node = self.nodes[sid]
            if node.requires_approval:
                decision = await self._wait_gate(node)
                if decision == "cancelled":
                    self.results[sid] = StepResult(sid, StepStatus.CANCELLED, error="run cancelled")
                    self.state_store.save_step(self.run_id, sid, "cancelled", {}, 0, 0, 0)
                    runnable.remove(sid)
                elif decision == "approve":
                    self._emit({"type": "approval_granted", "step_id": sid})
                    self.state_store.set_run_status(self.run_id, "running")
                else:  # reject | expired
                    status = StepStatus.REJECTED
                    self.results[sid] = StepResult(sid, status, error=f"gate_{decision}")
                    self.state_store.save_step(self.run_id, sid, "skipped", {}, 0, 0, 0)
                    self._emit({"type": "step_rejected", "step_id": sid, "decision": decision})
                    runnable.remove(sid)

        if not runnable or self.cancel_requested:
            for sid in runnable:
                if sid not in self.results or self.results[sid].status == StepStatus.AWAITING_APPROVAL:
                    self.results[sid] = StepResult(sid, StepStatus.CANCELLED, error="run cancelled")
                    self.state_store.save_step(self.run_id, sid, "cancelled", {}, 0, 0, 0)
                    self._emit({"type": "step_cancelled", "step_id": sid})
            return

        executor = ThreadPoolExecutor(max_workers=min(self.max_workers, len(runnable)),
                                      thread_name_prefix=f"dag-{self.run_id}")
        try:
            coros = []
            for sid in runnable:
                node = self.nodes[sid]
                self.results[sid] = StepResult(sid, StepStatus.RUNNING)
                upstream = {d: outputs.get(d, {}) for d in node.depends_on}
                coros.append(self._run_step(node, upstream, executor))
            gathered = await asyncio.gather(*coros, return_exceptions=True)
            for item in gathered:
                if isinstance(item, StepResult) and item.status == StepStatus.COMPLETED:
                    outputs[item.step_id] = item.output
                elif isinstance(item, asyncio.CancelledError):
                    for sid in runnable:
                        if self.results[sid].status == StepStatus.RUNNING:
                            self.results[sid] = StepResult(sid, StepStatus.CANCELLED, error="run cancelled")
                            self.state_store.save_step(self.run_id, sid, "cancelled", {}, 0, 0, 0)
                elif isinstance(item, Exception):
                    LOGGER.exception("step coroutine crashed", extra={"run_id": self.run_id, "step_id": ""})
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    # ------------------------------------------------------------------
    async def run(self) -> dict[str, Any]:
        """Execute (or resume) the run; always returns a summary dict.

        Task cancellation is folded into a `cancelled` summary rather than
        propagating — callers (API cancel endpoint, supervisors) read the
        terminal status from the summary / store.
        """
        self.state_store.create_run(
            self.run_id, self.workflow_id, [n.to_dict() for n in self.nodes.values()])
        self.state_store.set_run_status(self.run_id, "running")
        self._emit({"type": "run_started", "run_id": self.run_id,
                    "steps": [n.to_dict() for n in self.nodes.values()]})
        started = time.perf_counter()
        outputs: dict[str, Any] = {}
        for sid in self.state_store.completed_steps(self.run_id):
            cp = self.state_store.get(self.run_id, sid)
            if cp is not None:
                outputs[sid] = cp.output
                self.results[sid] = StepResult(sid, StepStatus.COMPLETED, output=cp.output,
                                               attempts=cp.attempts, latency_ms=cp.latency_ms,
                                               tokens=cp.tokens)
                # Re-commit cost idempotently so a resumed run's ledger is whole.
                node = self.nodes.get(sid)
                if node is not None:
                    self.cost_tracker.record(sid, node.agent, node.model,
                                             node.approx_input_tokens, node.approx_output_tokens,
                                             cp.latency_ms)
        try:
            for level in self._levels:
                await self._run_level(level, outputs)
                if self.cancel_requested:
                    break
        except asyncio.CancelledError:
            self.request_cancel()
            for sid in self.nodes:
                cur = self.results.get(sid)
                if cur is None or cur.status in (StepStatus.PENDING, StepStatus.RUNNING, StepStatus.AWAITING_APPROVAL):
                    self.results[sid] = StepResult(sid, StepStatus.CANCELLED, error="run cancelled")
                    self.state_store.save_step(self.run_id, sid, "cancelled", {}, 0, 0, 0)

        # Any step never reached (cancel break) is cancelled, not pending.
        for sid in self.nodes:
            if sid not in self.results:
                self.results[sid] = StepResult(sid, StepStatus.CANCELLED, error="run cancelled")
                self.state_store.save_step(self.run_id, sid, "cancelled", {}, 0, 0, 0)

        wall_ms = int((time.perf_counter() - started) * 1000)
        counts: dict[str, int] = {}
        for r in self.results.values():
            counts[r.status.value] = counts.get(r.status.value, 0) + 1
        if counts.get("cancelled") or self.cancel_requested:
            status = "cancelled"
        elif counts.get("failed"):
            status = "failed"
        else:
            status = "completed"
        self.state_store.set_run_status(self.run_id, status)
        summary: dict[str, Any] = {
            "run_id": self.run_id,
            "workflow_id": self.workflow_id,
            "status": status,
            "wall_ms": wall_ms,
            "total_steps": len(self.nodes),
            "status_counts": counts,
            "results": {sid: r.to_dict() for sid, r in self.results.items()},
            "cost": self.cost_tracker.summary(),
            "checkpoints": self.state_store.run_checkpoints(self.run_id),
            "audit": self.state_store.list_audit(self.run_id),
        }
        self._emit({"type": "run_completed" if status != "cancelled" else "run_cancelled", **summary})
        return summary

    async def resume(self) -> dict[str, Any]:
        """Replay-from-failure: completed checkpoints replay, the rest re-run."""
        return await self.run()

    @classmethod
    def from_dict(cls, data: dict[str, Any], **kwargs: Any) -> DAGRunner:
        nodes = [DAGNode(**{k: v for k, v in n.items() if k in DAGNode.__dataclass_fields__})
                 for n in data.get("steps", [])]
        return cls(nodes, **kwargs)


def sequential_baseline_ms(nodes: list[DAGNode]) -> int:
    return sum(n.latency_ms for n in nodes)


def parallel_lower_bound_ms(runner: DAGRunner) -> int:
    """Critical-path length — theoretical floor for parallel execution."""
    by_id = runner.nodes
    memo: dict[str, int] = {}

    def longest(sid: str) -> int:
        if sid not in memo:
            deps = by_id[sid].depends_on
            memo[sid] = by_id[sid].latency_ms + (max((longest(d) for d in deps), default=0))
        return memo[sid]

    return max((longest(s) for s in by_id), default=0)
