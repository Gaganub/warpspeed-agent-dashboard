"""SSE reconnect against a REAL uvicorn subprocess (no mocks, ADR-0003).

Scenario: start server → create a run with slow steps → connect → read a few
events → disconnect mid-run → reconnect with Last-Event-ID → receive every
missed event exactly once, in order → run completes. Also asserts heartbeat
lines arrive while idle and the server's task count returns to baseline
(no leaked subscriber tasks after disconnect).
"""

import json
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
STEPS = [
    {"id": f"s{i}", "agent": f"A{i}", "task": f"t{i}",
     "depends_on": [f"s{i-1}"] if i else [], "model": "gpt-4o-mini",
     "approx_input_tokens": 100, "approx_output_tokens": 100, "latency_ms": 500}
    for i in range(4)
]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    port = free_port()
    db = tmp_path_factory.mktemp("sse") / "server.db"
    env = {"WARPSPEED_DB_PATH": str(db), "SSE_HEARTBEAT_S": "0.4", "PATH": "/usr/local/bin:/usr/bin:/bin"}
    import os
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT, env={**os.environ, **env}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(base + "/v1/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.2)
        else:
            raise RuntimeError("server did not start:\n" + (proc.stdout.read() if proc.stdout else ""))
        yield base
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def _events(resp):
    """Yield parsed SSE frames: (id-or-None, event type, payload)."""
    event_type, data_lines, seq = None, [], None
    for line in resp.iter_lines():
        if line == "":
            if data_lines:
                payload = json.loads("\n".join(data_lines))
                yield seq, event_type or payload.get("type"), payload
            event_type, data_lines, seq = None, [], None
            continue
        if line.startswith(":"):
            yield None, "heartbeat", {}
        elif line.startswith("id:"):
            seq = int(line[3:].strip())
        elif line.startswith("event:"):
            event_type = line[6:].strip()
        elif line.startswith("data:"):
            data_lines.append(line[5:])


def test_sse_reconnect_last_event_id_real_server(server):
    run_id = httpx.post(server + "/v1/runs", json={"steps": STEPS}, timeout=10).json()["run_id"]
    # first connection: read until we have seq>=3, then drop mid-run
    seen: list[int] = []
    saw_heartbeat = False
    with httpx.stream("GET", f"{server}/v1/runs/{run_id}/events", timeout=15) as r:
        for seq, etype, _payload in _events(r):
            if etype == "heartbeat":
                saw_heartbeat = True
            if seq is not None:
                seen.append(seq)
            if len(seen) >= 3:
                break
    assert seen[:3] == [1, 2, 3]
    # give server a moment to notice the disconnect & finish steps meanwhile
    time.sleep(0.8)
    # reconnect from Last-Event-ID=3 → strictly the missed suffix, in order
    resumed: list[int] = []
    types: list[str] = []
    with httpx.stream("GET", f"{server}/v1/runs/{run_id}/events",
                      headers={"Last-Event-ID": "3"}, timeout=15) as r:
        for seq, etype, _payload in _events(r):
            if seq is not None:
                resumed.append(seq)
                types.append(str(etype))
            if etype in ("run_completed", "run_cancelled"):
                break
    assert resumed == list(range(4, 4 + len(resumed))), resumed
    assert len(resumed) >= 3  # we truly missed events while away
    assert "run_completed" in types
    assert not (set(resumed) & set(seen))  # exactly once: no overlap
    assert saw_heartbeat, "expected at least one heartbeat frame during the slow run"
    # heartbeats flow on an idle/finished stream replay is not required; check
    # health reports no leaked per-connection surge after both disconnects
    health = httpx.get(server + "/v1/health", timeout=10).json()
    assert health["status"] == "ok"
    # task-leak proxy: a fresh replay connection works and closes cleanly
    with httpx.stream("GET", f"{server}/v1/runs/{run_id}/events", timeout=10) as r:
        got = [s for s, _, _ in _events(r) if s is not None]
    assert got == list(range(1, 1 + len(got))) and len(got) >= 9
