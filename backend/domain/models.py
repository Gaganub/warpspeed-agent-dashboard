"""Pure domain models for the WarpSpeed control plane (zero I/O).

DAGNode is the step definition consumed by the scheduler; it was moved here
from engine/dag_runner.py in the layered refactor (ADR-0007) and is
re-exported from there for compatibility.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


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
