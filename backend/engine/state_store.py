"""Step checkpointing & replay-from-failure support.

Every completed step is persisted as a Checkpoint so a run can be
resumed after a crash or failure without re-executing upstream steps.
Backed by an in-memory dict with optional JSON file persistence.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class Checkpoint:
    run_id: str
    step_id: str
    status: str  # completed | failed | skipped
    output: dict = field(default_factory=dict)
    tokens: int = 0
    latency_ms: int = 0
    attempts: int = 1
    ts: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "step_id": self.step_id,
            "status": self.status,
            "output": self.output,
            "tokens": self.tokens,
            "latency_ms": self.latency_ms,
            "attempts": self.attempts,
            "ts": self.ts,
        }


class StateStore:
    """Thread-safe checkpoint store with optional JSON persistence."""

    def __init__(self, persist_path: Optional[str] = None):
        self._lock = threading.Lock()
        self._checkpoints: Dict[str, Dict[str, Checkpoint]] = {}  # run_id -> step_id -> cp
        self._persist_path = Path(persist_path) if persist_path else None
        if self._persist_path and self._persist_path.exists():
            self._load()

    # -- writes ---------------------------------------------------------
    def save(self, cp: Checkpoint) -> None:
        with self._lock:
            self._checkpoints.setdefault(cp.run_id, {})[cp.step_id] = cp
            self._flush_locked()

    def save_step(self, run_id: str, step_id: str, status: str, output: dict | None = None,
                  tokens: int = 0, latency_ms: int = 0, attempts: int = 1) -> Checkpoint:
        cp = Checkpoint(run_id=run_id, step_id=step_id, status=status,
                        output=output or {}, tokens=tokens, latency_ms=latency_ms, attempts=attempts)
        self.save(cp)
        return cp

    # -- reads ----------------------------------------------------------
    def get(self, run_id: str, step_id: str) -> Optional[Checkpoint]:
        with self._lock:
            return self._checkpoints.get(run_id, {}).get(step_id)

    def completed_steps(self, run_id: str) -> List[str]:
        with self._lock:
            return [sid for sid, cp in self._checkpoints.get(run_id, {}).items() if cp.status == "completed"]

    def is_completed(self, run_id: str, step_id: str) -> bool:
        cp = self.get(run_id, step_id)
        return cp is not None and cp.status == "completed"

    def run_checkpoints(self, run_id: str) -> List[dict]:
        with self._lock:
            return [cp.to_dict() for cp in self._checkpoints.get(run_id, {}).values()]

    def clear_run(self, run_id: str) -> None:
        with self._lock:
            self._checkpoints.pop(run_id, None)
            self._flush_locked()

    # -- persistence ----------------------------------------------------
    def _flush_locked(self) -> None:
        if not self._persist_path:
            return
        data = {rid: {sid: cp.to_dict() for sid, cp in steps.items()}
                for rid, steps in self._checkpoints.items()}
        self._persist_path.parent.mkdir(parents=True, exist_ok=True)
        self._persist_path.write_text(json.dumps(data, indent=2))

    def _load(self) -> None:
        try:
            data = json.loads(self._persist_path.read_text())  # type: ignore[union-attr]
            for rid, steps in data.items():
                for sid, raw in steps.items():
                    self._checkpoints.setdefault(rid, {})[sid] = Checkpoint(**raw)
        except (json.JSONDecodeError, TypeError):
            pass
