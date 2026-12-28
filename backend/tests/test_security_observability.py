"""Makeover Phase 1b tests: auth/roles, rate limiting, idempotency, metrics,
repository factory, Alembic migration, cancellation orphan check (ADR-0008/0009/0010).
"""

from __future__ import annotations

import asyncio
import os
import sqlite3
import subprocess
import sys
import time

import pytest
from backend.api.security import TokenBucketLimiter
from backend.engine.dag_runner import DAGNode, DAGRunner
from backend.engine.repository import get_repository
from backend.engine.state_store import StateStore
from backend.main import create_app
from backend.settings import Settings
from fastapi.testclient import TestClient

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _settings(**kw) -> Settings:
    base = {"api_keys_operator": "op-test-key", "api_keys_viewer": "view-test-key",
            "rate_limit_per_minute": 0}
    base.update(kw)
    return Settings(_env_file=None, **base)


def _client(settings: Settings) -> TestClient:
    return TestClient(create_app(store=StateStore(), heartbeat_s=0.2, settings=settings))


def test_auth_disabled_by_default_is_open():
    client = TestClient(create_app(store=StateStore(), heartbeat_s=0.2))
    assert client.get("/v1/health").status_code == 200
    resp = client.post("/v1/runs", json={"workflow_id": "support-triage-v1", "auto_approve": True})
    assert resp.status_code == 202


def test_auth_roles_operator_viewer_and_rejections():
    client = _client(_settings())
    assert client.get("/v1/health").status_code == 200  # liveness stays open
    assert client.get("/v1/workflows").status_code == 401  # no key
    assert client.get("/v1/workflows", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/v1/workflows", headers={"X-API-Key": "view-test-key"}).status_code == 200
    assert client.get("/v1/workflows", headers={"X-API-Key": "op-test-key"}).status_code == 200
    # viewer is read-only
    resp = client.post("/v1/runs", headers={"X-API-Key": "view-test-key"},
                       json={"workflow_id": "support-triage-v1"})
    assert resp.status_code == 403
    # operator may create runs
    resp = client.post("/v1/runs", headers={"X-API-Key": "op-test-key"},
                       json={"workflow_id": "support-triage-v1", "auto_approve": True})
    assert resp.status_code == 202


def test_sse_events_accept_query_api_key_for_eventsource():
    with _client(_settings()) as client:
        _sse_query_key_flow(client)


def _sse_query_key_flow(client: TestClient) -> None:
    run = client.post("/v1/runs", headers={"X-API-Key": "op-test-key"},
                      json={"workflow_id": "support-triage-v1", "auto_approve": True}).json()
    # wait briefly for completion so the stream is a pure replay
    for _ in range(100):
        detail = client.get(f"/v1/runs/{run['run_id']}", headers={"X-API-Key": "view-test-key"}).json()
        if detail.get("status") == "completed":
            break
        time.sleep(0.05)
    assert detail.get("status") == "completed"
    denied = client.get(f"/v1/runs/{run['run_id']}/events")
    assert denied.status_code == 401
    ok = client.get(f"/v1/runs/{run['run_id']}/events?api_key=view-test-key")
    assert ok.status_code == 200
    assert "run_completed" in ok.text or "step_completed" in ok.text


def test_rate_limit_returns_429_and_bucket_refills_shape():
    limiter = TokenBucketLimiter(per_minute=2)
    assert limiter.allow("c1") and limiter.allow("c1")
    assert not limiter.allow("c1")  # burst exhausted
    assert limiter.allow("c2")  # other client unaffected
    assert TokenBucketLimiter(per_minute=0).allow("any")  # disabled = always allow

    client = _client(_settings(rate_limit_per_minute=3))
    codes = [client.get("/v1/workflows", headers={"X-API-Key": "view-test-key"}).status_code
             for _ in range(4)]
    assert codes[:3] == [200, 200, 200]
    assert codes[3] == 429


def test_idempotent_run_creation_header_and_body():
    with TestClient(create_app(store=StateStore(), heartbeat_s=0.2)) as client:
        _idempotent_flow(client)


def _idempotent_flow(client: TestClient) -> None:
    body = {"workflow_id": "support-triage-v1", "auto_approve": True}
    first = client.post("/v1/runs", json=body, headers={"Idempotency-Key": "req-123"})
    assert first.status_code == 202
    second = client.post("/v1/runs", json=body, headers={"Idempotency-Key": "req-123"})
    assert second.status_code == 200  # replay, not a duplicate
    assert second.json()["run_id"] == first.json()["run_id"]

    third = client.post("/v1/runs", json={**body, "idempotency_key": "req-456"})
    fourth = client.post("/v1/runs", json={**body, "idempotency_key": "req-456"})
    assert fourth.json()["run_id"] == third.json()["run_id"]

    other = client.post("/v1/runs", json=body)  # no key -> fresh run
    assert other.json()["run_id"] not in {first.json()["run_id"], third.json()["run_id"]}


def test_metrics_endpoint_exposes_run_and_step_series():
    with TestClient(create_app(store=StateStore(), heartbeat_s=0.2)) as client:
        _metrics_flow(client)


def _metrics_flow(client: TestClient) -> None:
    before = client.get("/metrics").text
    assert "warpspeed_runs_total" in before  # series exists (counter created)
    run = client.post("/v1/runs", json={"workflow_id": "support-triage-v1",
                                        "auto_approve": True}).json()
    for _ in range(100):
        if client.get(f"/v1/runs/{run['run_id']}").json().get("status") == "completed":
            break
        time.sleep(0.05)
    text = client.get("/v1/metrics").text
    assert 'warpspeed_runs_total{status="completed"}' in text
    assert "warpspeed_step_duration_seconds" in text
    assert "warpspeed_tokens_total" in text
    assert "warpspeed_cost_usd_total" in text
    assert "warpspeed_sse_connections" in text


def test_settings_role_resolution():
    s = _settings()
    assert s.auth_enabled
    assert s.role_for_key("op-test-key") == "operator"
    assert s.role_for_key("view-test-key") == "viewer"
    assert s.role_for_key("nope") is None
    assert s.role_for_key(None) is None
    assert not Settings(_env_file=None).auth_enabled


def test_repository_factory_postgres_is_explicit_not_silent():
    with pytest.raises(NotImplementedError, match="ADR-0008"):
        get_repository(Settings(_env_file=None, database_url="postgresql://localhost/x"))


def test_alembic_migration_builds_working_schema(tmp_path):
    db = tmp_path / "migrated.db"
    env = {**os.environ, "WARPSPEED_DB_PATH": str(db)}
    env.pop("WARPSPEED_DATABASE_URL", None)
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr[-2000:]
    conn = sqlite3.connect(str(db))
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"runs", "checkpoints", "events", "gates", "audit_log", "idempotency_keys"} <= tables
    # the application store works against the migrated schema
    store = StateStore(str(db))
    store.create_run("mig-run", "support-triage-v1", [{"id": "a"}])
    assert store.get_run_meta("mig-run") is not None
    assert store.record_idempotency_key("k1", "mig-run", "support-triage-v1")
    assert store.get_idempotent_run("k1") == "mig-run"
    conn.close()


def test_cancel_leaves_no_orphan_tasks():
    async def scenario() -> None:
        baseline = len(asyncio.all_tasks())

        def fn(node, upstream):  # sync step fn runs in the default executor
            time.sleep(0.4)
            return {"ok": True}

        runner = DAGRunner(
            [DAGNode(id="a", agent="A", task="a", latency_ms=5),
             DAGNode(id="b", agent="B", task="b", depends_on=["a"], latency_ms=5)],
            step_fn=fn, state_store=StateStore())
        task = asyncio.create_task(runner.run())
        await asyncio.sleep(0.05)
        task.cancel()
        summary = await task
        assert summary["status"] == "cancelled"
        # give executor threads a moment; asyncio tasks must be back to baseline
        for _ in range(50):
            if len(asyncio.all_tasks()) <= baseline:
                break
            await asyncio.sleep(0.02)
        assert len(asyncio.all_tasks()) <= baseline

    asyncio.run(scenario())


def test_tracing_disabled_without_endpoint_and_metric_guards():
    from backend.observability import record_step_event, setup_tracing

    class _App:
        pass

    assert setup_tracing(_App(), None) is False
    record_step_event({"type": "step_failed", "step_id": "x"})  # must not raise
    record_step_event({"type": "something_else"})  # ignored
    record_step_event({})  # malformed tolerated
