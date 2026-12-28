"""API tests via TestClient (in-process ASGI) — endpoints, gates, cancel, history."""

import json
import time

from backend.engine.state_store import StateStore
from backend.main import create_app
from fastapi.testclient import TestClient

FAST_STEPS = [
    {"id": "a", "agent": "A", "task": "a", "depends_on": [], "model": "gpt-4o-mini",
     "approx_input_tokens": 1000, "approx_output_tokens": 500, "latency_ms": 30},
    {"id": "b", "agent": "B", "task": "b", "depends_on": ["a"], "model": "gpt-4o-mini",
     "approx_input_tokens": 1000, "approx_output_tokens": 500, "latency_ms": 30},
]
GATED_STEPS = FAST_STEPS + [
    {"id": "risk", "agent": "Risk", "task": "risky", "depends_on": ["b"], "model": "gpt-4o",
     "requires_approval": True, "approx_input_tokens": 2000, "approx_output_tokens": 1000, "latency_ms": 30},
    {"id": "done", "agent": "D", "task": "d", "depends_on": ["risk"], "model": "gpt-4o-mini",
     "approx_input_tokens": 500, "approx_output_tokens": 500, "latency_ms": 30},
]


def make_client(tmp_path=None, **kw):
    store = StateStore(tmp_path / "api.db") if tmp_path else StateStore()
    client = TestClient(create_app(store=store, heartbeat_s=0.2, **kw))
    client.__enter__()  # keep the portal loop (and background run tasks) alive
    return client, store


def _token_from_events(client, run_id):
    with client.stream("GET", f"/v1/runs/{run_id}/events") as r:
        for line in r.iter_lines():
            if line.startswith("data:") and "approval_required" in line:
                return json.loads(line[5:])["approval_token"]
    raise AssertionError("no approval_required event")


def test_health_and_workflows(tmp_path):
    client, _ = make_client(tmp_path)
    assert client.get("/v1/health").json()["status"] == "ok"
    assert client.get("/health").status_code == 200
    wfs = client.get("/v1/workflows").json()["workflows"]
    assert {w["id"] for w in wfs} == {"diligence-v1", "support-triage-v1",
                                              "incident-response-v1", "vendor-risk-review-v1"}
    assert client.get("/v1/workflows/nope").status_code == 404
    # legacy alias works
    assert client.get("/api/workflows").status_code == 200


def test_run_auto_approve_completes_and_history(tmp_path):
    client, store = make_client(tmp_path)
    res = client.post("/v1/runs", json={"steps": GATED_STEPS, "auto_approve": True})
    assert res.status_code == 202
    run_id = res.json()["run_id"]
    with client.stream("GET", f"/v1/runs/{run_id}/events") as r:
        body = "".join(r.iter_text())
    assert "run_completed" in body and '"completed"' in body
    summary = client.get(f"/v1/runs/{run_id}").json()
    assert summary["status"] == "completed"
    assert summary["status_counts"]["completed"] == 4
    assert summary["cost"]["committed_usd"] > 0
    # audit recorded the policy decision
    audit = client.get(f"/v1/runs/{run_id}/audit").json()["audit"]
    assert [(a["decision"], a["actor"]) for a in audit] == [("approve", "policy:auto_approve")]
    # history endpoint backed by the store
    hist = client.get("/v1/runs").json()["runs"]
    assert any(h["run_id"] == run_id and h["status"] == "completed" for h in hist)
    assert store.max_event_seq(run_id) >= 5


def test_gate_token_required_single_use_and_reject_path(tmp_path):
    client, _ = make_client(tmp_path)
    run_id = client.post("/v1/runs", json={"steps": GATED_STEPS}).json()["run_id"]

    def drain_until_gate():
        with client.stream("GET", f"/v1/runs/{run_id}/events") as r:
            for line in r.iter_lines():
                if line.startswith("data:") and "approval_required" in line:
                    return json.loads(line[5:])["approval_token"]
        raise AssertionError("gate never arrived")

    token = drain_until_gate()
    # forged token → 409, gate stays pending
    bad = client.post(f"/v1/runs/{run_id}/approve", json={"token": "forged", "decision": "approve"})
    assert bad.status_code == 409
    gates = client.get(f"/v1/runs/{run_id}/gates").json()["gates"]
    assert gates and gates[0]["status"] == "pending"
    # real token, reject → downstream skipped, run completes with rejection accounted
    ok = client.post(f"/v1/runs/{run_id}/approve",
                     json={"token": token, "decision": "reject", "actor": "partner@lightspeed.example"})
    assert ok.status_code == 200 and ok.json()["applied"] == "live"
    replay = client.post(f"/v1/runs/{run_id}/approve", json={"token": token, "decision": "approve"})
    assert replay.status_code == 409
    summary = client.get(f"/v1/runs/{run_id}").json()
    assert summary["status_counts"]["rejected"] == 1
    assert summary["status_counts"]["skipped"] == 1
    audit = client.get(f"/v1/runs/{run_id}/audit").json()["audit"]
    assert [(a["decision"], a["actor"]) for a in audit] == [("reject", "partner@lightspeed.example")]


def test_sse_last_event_id_replay_exactly_once(tmp_path):
    client, _ = make_client(tmp_path)
    run_id = client.post("/v1/runs", json={"steps": FAST_STEPS, "auto_approve": True}).json()["run_id"]
    # first connection: read a few events then drop
    seen: list[int] = []
    with client.stream("GET", f"/v1/runs/{run_id}/events") as r:
        for line in r.iter_lines():
            if line.startswith("id:"):
                seen.append(int(line[3:].strip()))
                if len(seen) >= 3:
                    break
    assert seen == [1, 2, 3]
    # reconnect with Last-Event-ID=3 → only missed events, in order, no dupes
    with client.stream("GET", f"/v1/runs/{run_id}/events",
                       headers={"Last-Event-ID": "3"}) as r:
        rest = [int(line[3:].strip()) for line in r.iter_lines() if line.startswith("id:")]
    assert rest == list(range(4, 4 + len(rest))) and len(rest) >= 3
    assert not (set(rest) & set(seen))


def test_cancel_endpoint_tears_down(tmp_path):
    client, _ = make_client(tmp_path)
    slow = [dict(s, latency_ms=800) for s in FAST_STEPS]
    run_id = client.post("/v1/runs", json={"steps": slow}).json()["run_id"]
    res = client.post(f"/v1/runs/{run_id}/cancel")
    assert res.status_code == 200
    assert res.json()["status"] == "cancelled"
    summary = client.get(f"/v1/runs/{run_id}").json()
    assert summary["status"] == "cancelled"


def test_restart_recovers_gate_and_resume_completes(tmp_path):
    """Phase 2 proof at API level: gate persisted → new app instance (restart)
    → recovery marks awaiting_approval → resume re-presents SAME token →
    approve → completes."""
    db = tmp_path / "restart.db"
    store1 = StateStore(db)
    client1 = TestClient(create_app(store=store1, heartbeat_s=0.2))
    with client1:
        run_id = client1.post("/v1/runs", json={"steps": GATED_STEPS}).json()["run_id"]
        # wait until gate pending in store
        token1 = None
        for _ in range(100):
            row = store1.get_gate(run_id, "risk")
            if row and row["status"] == "pending":
                token1 = row["token"]
                break
            time.sleep(0.05)
        assert token1
    # client1 shutdown cancels the in-flight task; gate row must survive
    store2 = StateStore(db)
    client2 = TestClient(create_app(store=store2, heartbeat_s=0.2))
    with client2:
        meta = client2.get(f"/v1/runs/{run_id}").json()
        assert meta["status"] in ("awaiting_approval", "cancelled", "interrupted")
        gates = client2.get(f"/v1/runs/{run_id}/gates").json()["gates"]
        assert gates and gates[0]["status"] == "pending"
        resumed = client2.post(f"/v1/runs/{run_id}/resume")
        assert resumed.status_code == 202
        token2 = _token_from_events(client2, run_id)
        assert token2 == token1  # same single-use token across restart
        ok = client2.post(f"/v1/runs/{run_id}/approve",
                          json={"token": token2, "decision": "approve", "actor": "restart-test"})
        assert ok.status_code == 200
        summary = {}
        for _ in range(100):
            summary = client2.get(f"/v1/runs/{run_id}").json()
            if summary.get("status") == "completed":
                break
            time.sleep(0.05)
        assert summary["status"] == "completed"
        assert summary["status_counts"]["completed"] == 4


def test_validation_errors(tmp_path):
    client, _ = make_client(tmp_path)
    assert client.post("/v1/runs", json={"workflow_id": "nope"}).status_code == 404
    cyclic = [dict(FAST_STEPS[0], depends_on=["b"]), dict(FAST_STEPS[1], depends_on=["a"])]
    res = client.post("/v1/runs", json={"steps": cyclic})
    assert res.status_code == 422 and "cycle" in res.json()["detail"].lower()
    assert client.get("/v1/runs/deadbeef").status_code == 404
    too_many = [dict(FAST_STEPS[0], id=f"s{i}", depends_on=[]) for i in range(101)]
    assert client.post("/v1/runs", json={"steps": too_many}).status_code == 422


def test_approve_without_live_runner_stores_decision(tmp_path):
    """Stored-decision path: decide while down, honoured on resume (409 on replay)."""
    client, store = make_client(tmp_path)
    store.create_run("manual1", "wf", GATED_STEPS)
    store.get_or_create_gate("manual1", "risk", "tok-abc", None)
    res = client.post("/v1/runs/manual1/approve",
                      json={"token": "tok-abc", "decision": "approve", "step_id": "risk", "actor": "ops"})
    assert res.status_code == 200 and res.json()["applied"] == "stored"
    assert client.post("/v1/runs/manual1/approve",
                       json={"token": "tok-abc", "decision": "approve", "step_id": "risk"}).status_code == 409
    audit = client.get("/v1/runs/manual1/audit").json()["audit"]
    assert [(a["decision"], a["actor"]) for a in audit] == [("approve", "ops")]
