"""Application context + dependency wiring (ADR-0007).

`AppContext` owns the live-run registry and the runner/broadcaster helpers
shared by the routers. `main.create_app` builds one context per app instance;
there is no module-level mutable state.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from backend.api.sse import fanout
from backend.domain.models import DAGNode
from backend.engine.cost_tracker import CostTracker
from backend.engine.dag_runner import DAGRunner
from backend.engine.repository import RunRepository
from backend.observability import COST_USD_TOTAL, RUNS_TOTAL, record_step_event
from backend.settings import Settings
from fastapi import HTTPException

LOGGER = logging.getLogger("warpspeed.api")
MAX_STEPS = 100


@dataclass
class RunRecord:
    runner: DAGRunner
    task: asyncio.Task[dict[str, Any]] | None = None
    summary: dict[str, Any] | None = None
    auto_approve: bool = False
    subscribers: set[asyncio.Queue[dict[str, Any]]] = field(default_factory=set)


@dataclass
class AppContext:
    settings: Settings
    store: RunRepository
    heartbeat_s: float
    subscriber_queue_max: int = 1000
    records: dict[str, RunRecord] = field(default_factory=dict)
    gate_raised_at: dict[tuple[str, str], float] = field(default_factory=dict)

    # -- runner construction -------------------------------------------------
    def build_runner(self, workflow_id: str, raw_steps: list[dict[str, Any]],
                     run_id: str | None = None) -> DAGRunner:
        if len(raw_steps) > MAX_STEPS:
            raise HTTPException(422, f"workflow has {len(raw_steps)} steps; max is {MAX_STEPS}")
        try:
            nodes = [DAGNode(**{k: v for k, v in s.items() if k in DAGNode.__dataclass_fields__})
                     for s in raw_steps]
            rid = run_id or uuid.uuid4().hex[:12]
            return DAGRunner(nodes, state_store=self.store, cost_tracker=CostTracker(),
                             on_event=self.broadcaster(rid), run_id=rid, workflow_id=workflow_id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    def levels_for(self, raw_steps: list[dict[str, Any]]) -> list[list[str]]:
        """Topological levels for an already-validated step list (idempotent replay)."""
        nodes = [DAGNode(**{k: v for k, v in s.items() if k in DAGNode.__dataclass_fields__})
                 for s in raw_steps]
        probe = DAGRunner(nodes, state_store=self.store, run_id="levels-probe")
        return probe.levels

    # -- event path -----------------------------------------------------------
    def broadcaster(self, run_id: str) -> Any:
        def on_event(event: dict[str, Any]) -> None:
            record_step_event(event)
            seq = self.store.append_event(run_id, event)
            stamped = {**event, "seq": seq}
            record = self.records.get(run_id)
            if record is None:
                return
            fanout(record.subscribers, stamped)
            if event.get("type") == "approval_required":
                self.gate_raised_at[(run_id, str(event.get("step_id", "")))] = time.time()
                if record.auto_approve:
                    runner = record.runner
                    step_id = str(event.get("step_id"))
                    token = str(event.get("approval_token"))

                    async def _auto() -> None:
                        try:
                            await runner.approve(step_id, token, actor="policy:auto_approve")
                        except Exception:
                            LOGGER.exception("auto-approve failed",
                                               extra={"run_id": run_id, "step_id": step_id})
                    asyncio.get_running_loop().create_task(_auto())
        return on_event

    async def drive(self, record: RunRecord) -> dict[str, Any]:
        try:
            record.summary = await record.runner.run()
        except Exception:
            LOGGER.exception("run driver crashed",
                             extra={"run_id": record.runner.run_id, "step_id": ""})
            record.summary = {"run_id": record.runner.run_id, "status": "failed",
                              "results": {}, "cost": record.runner.cost_tracker.summary(),
                              "checkpoints": self.store.run_checkpoints(record.runner.run_id)}
        try:
            status = str((record.summary or {}).get("status", "failed"))
            RUNS_TOTAL.labels(status=status).inc()
            COST_USD_TOTAL.inc(float(((record.summary or {}).get("cost") or {}).get("committed_usd", 0.0)))
        except Exception:
            LOGGER.debug("run metrics skipped", extra={"run_id": record.runner.run_id, "step_id": ""})
        return record.summary
