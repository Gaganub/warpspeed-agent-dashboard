"""Crash-safe checkpoint store — SQLite (WAL) backing (ADR-0001).

Every checkpoint, run row, gate, event and audit entry is committed in a
single SQLite transaction with ``synchronous=FULL``: once ``save_step``
returns, the data survives process death (``os._exit`` included) and power
loss up to the OS fsync boundary. This replaces the v1 whole-file JSON
rewrite (non-atomic, silently swallowed corruption on load — AUDIT G1).

Thread-safe: one connection guarded by an RLock; WAL lets readers proceed
concurrently with the single writer in practice for this workload.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    workflow_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'created',
    nodes_json TEXT NOT NULL DEFAULT '[]',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS checkpoints (
    run_id TEXT NOT NULL,
    step_id TEXT NOT NULL,
    status TEXT NOT NULL,
    output_json TEXT NOT NULL DEFAULT '{}',
    tokens INTEGER NOT NULL DEFAULT 0,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    ts REAL NOT NULL,
    PRIMARY KEY (run_id, step_id)
);
CREATE TABLE IF NOT EXISTS events (
    run_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    type TEXT NOT NULL,
    step_id TEXT,
    payload_json TEXT NOT NULL,
    ts REAL NOT NULL,
    PRIMARY KEY (run_id, seq)
);
CREATE TABLE IF NOT EXISTS gates (
    run_id TEXT NOT NULL,
    step_id TEXT NOT NULL,
    token TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    decision TEXT,
    actor TEXT,
    expires_at REAL,
    created_at REAL NOT NULL,
    decided_at REAL,
    PRIMARY KEY (run_id, step_id)
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    step_id TEXT NOT NULL,
    actor TEXT NOT NULL,
    decision TEXT NOT NULL,
    token_hash TEXT NOT NULL DEFAULT '',
    payload_hash TEXT NOT NULL DEFAULT '',
    payload_json TEXT NOT NULL DEFAULT '{}',
    ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_run_seq ON events(run_id, seq);
CREATE INDEX IF NOT EXISTS idx_audit_run ON audit_log(run_id, id);
CREATE TABLE IF NOT EXISTS idempotency_keys (
    key TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    workflow_id TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
"""


@dataclass
class Checkpoint:
    run_id: str
    step_id: str
    status: str  # completed | failed | skipped | cancelled | rejected
    output: dict[str, Any] = field(default_factory=dict)
    tokens: int = 0
    latency_ms: int = 0
    attempts: int = 1
    ts: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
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
    """SQLite-backed (WAL) checkpoint / gate / event / audit store."""

    def __init__(self, persist_path: str | Path | None = None) -> None:
        self._lock = threading.RLock()
        if persist_path is None:
            target = ":memory:"
        else:
            target = str(persist_path)
            if target != ":memory:":
                Path(target).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(target, check_same_thread=False, timeout=30.0)
        self._conn.row_factory = sqlite3.Row
        with self._lock, self._conn:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=FULL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.executescript(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- runs -----------------------------------------------------------
    def create_run(self, run_id: str, workflow_id: str = "", nodes: list[dict[str, Any]] | None = None) -> None:
        now = time.time()
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO runs(run_id, workflow_id, status, nodes_json, created_at, updated_at)"
                " VALUES(?,?,?,?,?,?)"
                " ON CONFLICT(run_id) DO NOTHING",
                (run_id, workflow_id, "created", json.dumps(nodes or []), now, now),
            )

    def set_run_status(self, run_id: str, status: str) -> None:
        with self._lock, self._conn:
            self.create_run(run_id)
            self._conn.execute(
                "UPDATE runs SET status=?, updated_at=? WHERE run_id=?", (status, time.time(), run_id)
            )

    def get_run_meta(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            return None
        out = dict(row)
        out["nodes"] = json.loads(out.pop("nodes_json") or "[]")
        return out

    def list_runs(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        runs: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["nodes"] = json.loads(item.pop("nodes_json") or "[]")
            item["checkpoints"] = self.run_checkpoints(item["run_id"])
            runs.append(item)
        return runs

    # -- checkpoints ------------------------------------------------------
    def save(self, cp: Checkpoint) -> None:
        with self._lock, self._conn:
            self.create_run(cp.run_id)
            self._conn.execute(
                "INSERT INTO checkpoints(run_id, step_id, status, output_json, tokens, latency_ms, attempts, ts)"
                " VALUES(?,?,?,?,?,?,?,?)"
                " ON CONFLICT(run_id, step_id) DO UPDATE SET status=excluded.status,"
                " output_json=excluded.output_json, tokens=excluded.tokens,"
                " latency_ms=excluded.latency_ms, attempts=excluded.attempts, ts=excluded.ts",
                (cp.run_id, cp.step_id, cp.status, json.dumps(cp.output), cp.tokens,
                 cp.latency_ms, cp.attempts, cp.ts),
            )

    def save_step(self, run_id: str, step_id: str, status: str, output: dict[str, Any] | None = None,
                  tokens: int = 0, latency_ms: int = 0, attempts: int = 1) -> Checkpoint:
        cp = Checkpoint(run_id=run_id, step_id=step_id, status=status,
                        output=output or {}, tokens=tokens, latency_ms=latency_ms, attempts=attempts)
        self.save(cp)
        return cp

    def get(self, run_id: str, step_id: str) -> Checkpoint | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM checkpoints WHERE run_id=? AND step_id=?", (run_id, step_id)
            ).fetchone()
        if row is None:
            return None
        return Checkpoint(run_id=row["run_id"], step_id=row["step_id"], status=row["status"],
                          output=json.loads(row["output_json"] or "{}"), tokens=row["tokens"],
                          latency_ms=row["latency_ms"], attempts=row["attempts"], ts=row["ts"])

    def completed_steps(self, run_id: str) -> list[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT step_id FROM checkpoints WHERE run_id=? AND status='completed'", (run_id,)
            ).fetchall()
        return [r["step_id"] for r in rows]

    def is_completed(self, run_id: str, step_id: str) -> bool:
        cp = self.get(run_id, step_id)
        return cp is not None and cp.status == "completed"

    def run_checkpoints(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM checkpoints WHERE run_id=? ORDER BY ts, step_id", (run_id,)
            ).fetchall()
        return [
            Checkpoint(run_id=r["run_id"], step_id=r["step_id"], status=r["status"],
                       output=json.loads(r["output_json"] or "{}"), tokens=r["tokens"],
                       latency_ms=r["latency_ms"], attempts=r["attempts"], ts=r["ts"]).to_dict()
            for r in rows
        ]

    def clear_run(self, run_id: str) -> None:
        """Delete a run's operational rows. Audit log is append-only: kept."""
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM checkpoints WHERE run_id=?", (run_id,))
            self._conn.execute("DELETE FROM events WHERE run_id=?", (run_id,))
            self._conn.execute("DELETE FROM gates WHERE run_id=?", (run_id,))
            self._conn.execute("DELETE FROM runs WHERE run_id=?", (run_id,))

    # -- events (SSE replay log, ADR-0003) --------------------------------
    def append_event(self, run_id: str, event: dict[str, Any]) -> int:
        """Append with per-run monotonic seq; returns the assigned seq."""
        with self._lock, self._conn:
            self.create_run(run_id)
            row = self._conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS m FROM events WHERE run_id=?", (run_id,)
            ).fetchone()
            seq = int(row["m"]) + 1
            payload = dict(event)
            payload["seq"] = seq
            self._conn.execute(
                "INSERT INTO events(run_id, seq, type, step_id, payload_json, ts) VALUES(?,?,?,?,?,?)",
                (run_id, seq, str(payload.get("type", "message")), payload.get("step_id"),
                 json.dumps(payload), float(payload.get("ts", time.time()))),
            )
            return seq

    def events_since(self, run_id: str, after_seq: int, limit: int = 10_000) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT payload_json FROM events WHERE run_id=? AND seq>? ORDER BY seq LIMIT ?",
                (run_id, after_seq, limit),
            ).fetchall()
        return [json.loads(r["payload_json"]) for r in rows]

    def max_event_seq(self, run_id: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS m FROM events WHERE run_id=?", (run_id,)
            ).fetchone()
        return int(row["m"])

    # -- gates (ADR-0002) ---------------------------------------------------
    def get_or_create_gate(self, run_id: str, step_id: str, token: str,
                           expires_at: float | None = None) -> dict[str, Any]:
        """Return the pending gate for (run, step), creating it if needed.

        A pending, unexpired gate is reused verbatim — this is what makes a
        gate survive process restart with the *same* single-use token.
        """
        now = time.time()
        with self._lock, self._conn:
            self.create_run(run_id)
            row = self._conn.execute(
                "SELECT * FROM gates WHERE run_id=? AND step_id=?", (run_id, step_id)
            ).fetchone()
            if row is not None and row["status"] == "pending":
                if row["expires_at"] is None or row["expires_at"] > now:
                    return dict(row)
                self._conn.execute(
                    "UPDATE gates SET status='expired', decision='expired', decided_at=? WHERE run_id=? AND step_id=?",
                    (now, run_id, step_id),
                )
            self._conn.execute(
                "INSERT INTO gates(run_id, step_id, token, status, expires_at, created_at)"
                " VALUES(?,?,?,'pending',?,?)"
                " ON CONFLICT(run_id, step_id) DO UPDATE SET token=excluded.token, status='pending',"
                " decision=NULL, actor=NULL, expires_at=excluded.expires_at,"
                " created_at=excluded.created_at, decided_at=NULL",
                (run_id, step_id, token, expires_at, now),
            )
            row = self._conn.execute(
                "SELECT * FROM gates WHERE run_id=? AND step_id=?", (run_id, step_id)
            ).fetchone()
            return dict(row)

    def get_gate(self, run_id: str, step_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM gates WHERE run_id=? AND step_id=?", (run_id, step_id)
            ).fetchone()
        return dict(row) if row is not None else None

    def pending_gates(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM gates WHERE status='pending' ORDER BY created_at").fetchall()
        return [dict(r) for r in rows]

    def consume_gate(self, run_id: str, step_id: str, token: str, decision: str,
                     actor: str = "operator", now: float | None = None) -> dict[str, Any]:
        """Atomically consume a gate. Returns {ok, reason, gate}.

        Single-use: the UPDATE only fires while status='pending' and the
        token matches and the gate has not expired — replay returns ok=False.
        """
        now = time.time() if now is None else now
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT * FROM gates WHERE run_id=? AND step_id=?", (run_id, step_id)
            ).fetchone()
            if row is None:
                return {"ok": False, "reason": "gate_not_found", "gate": None}
            if row["status"] != "pending":
                return {"ok": False, "reason": f"gate_already_{row['status']}", "gate": dict(row)}
            if row["expires_at"] is not None and row["expires_at"] <= now:
                self._conn.execute(
                    "UPDATE gates SET status='expired', decision='expired', decided_at=? WHERE run_id=? AND step_id=?",
                    (now, run_id, step_id),
                )
                return {"ok": False, "reason": "gate_expired", "gate": dict(row)}
            if row["token"] != token:
                return {"ok": False, "reason": "token_mismatch", "gate": dict(row)}
            cur = self._conn.execute(
                "UPDATE gates SET status='decided', decision=?, actor=?, decided_at=?"
                " WHERE run_id=? AND step_id=? AND status='pending'",
                (decision, actor, now, run_id, step_id),
            )
            if cur.rowcount != 1:  # lost a race — replay
                return {"ok": False, "reason": "gate_already_decided", "gate": dict(row)}
            decided = self._conn.execute(
                "SELECT * FROM gates WHERE run_id=? AND step_id=?", (run_id, step_id)
            ).fetchone()
            return {"ok": True, "reason": "ok", "gate": dict(decided)}

    def expire_gate(self, run_id: str, step_id: str, now: float | None = None) -> bool:
        """Mark a pending gate expired (system path). True if it was pending."""
        now = time.time() if now is None else now
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE gates SET status='expired', decision='expired', actor='system', decided_at=?"
                " WHERE run_id=? AND step_id=? AND status='pending'",
                (now, run_id, step_id),
            )
            return cur.rowcount == 1

    # -- audit log (append-only) --------------------------------------------
    def append_audit(self, run_id: str, step_id: str, actor: str, decision: str,
                     token_hash: str = "", payload_hash: str = "",
                     payload: dict[str, Any] | None = None) -> int:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO audit_log(run_id, step_id, actor, decision, token_hash, payload_hash, payload_json, ts)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (run_id, step_id, actor, decision, token_hash, payload_hash,
                 json.dumps(payload or {}), time.time()),
            )
            return int(cur.lastrowid or 0)

    def list_audit(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM audit_log WHERE run_id=? ORDER BY id", (run_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    # -- idempotency (ADR-0009) ----------------------------------------------
    def get_idempotent_run(self, key: str) -> str | None:
        """Return the run_id previously created for this idempotency key."""
        with self._lock:
            row = self._conn.execute(
                "SELECT run_id FROM idempotency_keys WHERE key=?", (key,)
            ).fetchone()
        return str(row["run_id"]) if row is not None else None

    def record_idempotency_key(self, key: str, run_id: str, workflow_id: str = "") -> bool:
        """Claim an idempotency key. False if it was already claimed (race lost)."""
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO idempotency_keys(key, run_id, workflow_id, created_at)"
                " VALUES(?,?,?,?)",
                (key, run_id, workflow_id, time.time()),
            )
            return cur.rowcount == 1
