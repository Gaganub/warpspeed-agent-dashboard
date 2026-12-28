"""Per-step token & USD accounting for agent runs.

Tracks input/output tokens per step, converts to USD using a
configurable price table, and aggregates run-level totals.
No API keys required — pricing is a static public table.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


# Public list prices per 1M tokens (USD). Override via CostTracker(prices=...).
DEFAULT_PRICES: Dict[str, Dict[str, float]] = {
    "gpt-4o": {"input": 2.50, "output": 10.00},
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "claude-sonnet": {"input": 3.00, "output": 15.00},
    "claude-haiku": {"input": 0.25, "output": 1.25},
    "gemini-flash": {"input": 0.075, "output": 0.30},
    "tool": {"input": 0.0, "output": 0.0},
}


@dataclass
class StepCost:
    step_id: str
    agent: str
    model: str
    input_tokens: int
    output_tokens: int
    usd: float
    latency_ms: int

    def to_dict(self) -> dict:
        return {
            "step_id": self.step_id,
            "agent": self.agent,
            "model": self.model,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.input_tokens + self.output_tokens,
            "usd": round(self.usd, 6),
            "latency_ms": self.latency_ms,
        }


@dataclass
class CostTracker:
    prices: Dict[str, Dict[str, float]] = field(default_factory=lambda: dict(DEFAULT_PRICES))
    _steps: List[StepCost] = field(default_factory=list)

    def record(
        self,
        step_id: str,
        agent: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        latency_ms: int,
    ) -> StepCost:
        price = self.prices.get(model, self.prices.get("tool", {"input": 0.0, "output": 0.0}))
        usd = (input_tokens / 1_000_000) * price["input"] + (output_tokens / 1_000_000) * price["output"]
        entry = StepCost(step_id, agent, model, input_tokens, output_tokens, round(usd, 6), latency_ms)
        self._steps.append(entry)
        return entry

    @property
    def steps(self) -> List[StepCost]:
        return list(self._steps)

    @property
    def total_tokens(self) -> int:
        return sum(s.input_tokens + s.output_tokens for s in self._steps)

    @property
    def total_usd(self) -> float:
        return round(sum(s.usd for s in self._steps), 6)

    @property
    def avg_latency_ms(self) -> int:
        if not self._steps:
            return 0
        return int(sum(s.latency_ms for s in self._steps) / len(self._steps))

    def summary(self) -> dict:
        return {
            "total_tokens": self.total_tokens,
            "total_usd": self.total_usd,
            "avg_latency_ms": self.avg_latency_ms,
            "steps": [s.to_dict() for s in self._steps],
        }

    def reset(self) -> None:
        self._steps.clear()
