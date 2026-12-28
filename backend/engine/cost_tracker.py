"""Per-step token & USD accounting — idempotent commit (ADR-0005).

Two ledgers, deliberately separate:
* **committed** — a step's cost, recorded exactly once per step_id. Replays /
  resumes return the existing entry instead of double-billing. Run totals are
  the sum of committed entries (exact rollup, Phase 5).
* **attempts** — every attempt at every step, including failures, at declared
  token counts. This is what providers actually bill for; surfacing it keeps
  the dashboard honest about retry spend.

Thread-safe (worker threads record attempts).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any

# Public list prices per 1M tokens (USD), verified 2026-01-15 — see docs/COST_MODEL.md.
PRICES_AS_OF = "2026-01-15"
DEFAULT_PRICES: dict[str, dict[str, float]] = {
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

    def to_dict(self) -> dict[str, Any]:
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
class AttemptCost:
    step_id: str
    agent: str
    model: str
    attempt: int
    input_tokens: int
    output_tokens: int
    usd: float
    latency_ms: int
    outcome: str  # completed | failed | timeout | cancelled
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "agent": self.agent,
            "model": self.model,
            "attempt": self.attempt,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.input_tokens + self.output_tokens,
            "usd": round(self.usd, 6),
            "latency_ms": self.latency_ms,
            "outcome": self.outcome,
            "error": self.error,
        }


class CostTracker:
    def __init__(self, prices: dict[str, dict[str, float]] | None = None) -> None:
        self.prices: dict[str, dict[str, float]] = prices or dict(DEFAULT_PRICES)
        self._lock = threading.Lock()
        self._committed: dict[str, StepCost] = {}
        self._attempts: list[AttemptCost] = []

    def _price(self, model: str, input_tokens: int, output_tokens: int) -> float:
        price = self.prices.get(model, self.prices.get("tool", {"input": 0.0, "output": 0.0}))
        return round((input_tokens / 1_000_000) * price["input"]
                     + (output_tokens / 1_000_000) * price["output"], 6)

    def record(self, step_id: str, agent: str, model: str, input_tokens: int,
               output_tokens: int, latency_ms: int) -> StepCost:
        """Commit a step's cost exactly once (idempotent per step_id)."""
        with self._lock:
            existing = self._committed.get(step_id)
            if existing is not None:
                return existing
            entry = StepCost(step_id, agent, model, input_tokens, output_tokens,
                             self._price(model, input_tokens, output_tokens), latency_ms)
            self._committed[step_id] = entry
            return entry

    def record_attempt(self, step_id: str, agent: str, model: str, attempt: int,
                       input_tokens: int, output_tokens: int, latency_ms: int,
                       outcome: str, error: str = "") -> AttemptCost:
        with self._lock:
            entry = AttemptCost(step_id, agent, model, attempt, input_tokens, output_tokens,
                                self._price(model, input_tokens, output_tokens), latency_ms,
                                outcome, error)
            self._attempts.append(entry)
            return entry

    @property
    def steps(self) -> list[StepCost]:
        with self._lock:
            return list(self._committed.values())

    @property
    def attempts(self) -> list[AttemptCost]:
        with self._lock:
            return list(self._attempts)

    @property
    def total_tokens(self) -> int:
        """Committed tokens (back-compat name; equals committed_tokens)."""
        return self.committed_tokens

    @property
    def committed_tokens(self) -> int:
        with self._lock:
            return sum(s.input_tokens + s.output_tokens for s in self._committed.values())

    @property
    def attempt_tokens(self) -> int:
        with self._lock:
            return sum(a.input_tokens + a.output_tokens for a in self._attempts)

    @property
    def total_usd(self) -> float:
        return self.committed_usd

    @property
    def committed_usd(self) -> float:
        with self._lock:
            return round(sum(s.usd for s in self._committed.values()), 6)

    @property
    def attempt_usd(self) -> float:
        with self._lock:
            return round(sum(a.usd for a in self._attempts), 6)

    @property
    def avg_latency_ms(self) -> int:
        with self._lock:
            vals = list(self._committed.values())
        if not vals:
            return 0
        return int(sum(s.latency_ms for s in vals) / len(vals))

    def summary(self) -> dict[str, Any]:
        with self._lock:
            committed = list(self._committed.values())
            attempts = list(self._attempts)
        committed_usd = round(sum(s.usd for s in committed), 6)
        return {
            "prices_as_of": PRICES_AS_OF,
            "total_tokens": sum(s.input_tokens + s.output_tokens for s in committed),
            "total_usd": committed_usd,
            "committed_tokens": sum(s.input_tokens + s.output_tokens for s in committed),
            "committed_usd": committed_usd,
            "attempt_tokens": sum(a.input_tokens + a.output_tokens for a in attempts),
            "attempt_usd": round(sum(a.usd for a in attempts), 6),
            "avg_latency_ms": self.avg_latency_ms,
            "steps": [s.to_dict() for s in committed],
            "attempts": [a.to_dict() for a in attempts],
        }

    def reset(self) -> None:
        with self._lock:
            self._committed.clear()
            self._attempts.clear()
