# Runbook — WarpSpeed Agent Dashboard operations

Day-2 operations for a self-hosted deployment. For architecture and
trade-offs see the README and [`docs/adr/`](adr/); for proof that the
recovery flows work see [`EVIDENCE.md`](EVIDENCE.md).

## Run / stop

```bash
cp .env.example .env            # first run only; set API keys for anything real
docker compose up --build -d    # frontend :5173, backend :8000
docker compose ps               # health status per container
docker compose logs -f backend  # structured JSON logs (run_id/step_id fields)
docker compose down             # stop (state volume kept)
```

Local (no Docker): `make dev` runs both servers; `make dev-backend` /
`make dev-frontend` for one at a time.

## Health & smoke checks

| Check | Command | Healthy looks like |
|---|---|---|
| Backend liveness | `curl localhost:8000/v1/health` | `{"status":"ok",...}` |
| Frontend | `curl localhost:5173/` | `200` + dashboard HTML |
| Metrics | `curl localhost:8000/metrics` | `warpspeed_*` series present |
| One full run | `POST /v1/runs {"workflow_id":"diligence-v1","auto_approve":true}` then watch `/v1/runs/{id}/events` to `run_completed` | 6 steps, cost committed once |
| OpenAPI UI (local only) | `http://localhost:8000/docs` | interactive `/v1` docs |

## State, backup, restore

All durable state (runs, checkpoints, SSE events, gates, audit log,
idempotency keys) lives in one SQLite WAL database:
`WARPSPEED_DB_PATH` (compose: `/data/state.db` on the `backend-data`
volume). Backup = stop writes briefly or snapshot the volume, then copy
`state.db` **together with** `state.db-wal` (WAL is checkpointed into the
main file on clean shutdown). Restore by placing the files back at the
same path and restarting. This is the entire blast radius of the
single-process design (ADR-0001/0008).

## Crash & restart recovery (drill)

1. Start a run with a gated workflow (`diligence-v1`, no `auto_approve`).
2. Wait for the approval gate; note the run id.
3. `docker compose kill backend` (or `kill -9` a local uvicorn).
4. `docker compose up -d backend` — on boot the lifespan recovery scan
   re-arms pending gates with the **same tokens** and marks stale steps
   `interrupted`.
5. Approve the gate in the UI. If the backend restarted, the decision is
   persisted and the UI shows **Resume from checkpoint** because the API
   answered `applied=stored`; click it (or `POST /v1/runs/{id}/resume`).
6. The run completes from checkpoint — completed steps are not
   re-executed and not re-charged. Verify via `GET /v1/runs/{id}/audit`
   (one decision row with a payload hash) and `/metrics`
   (`warpspeed_cost_usd_total` increased once per step).

## Authentication & keys

- Set `WARPSPEED_API_KEYS_OPERATOR` / `WARPSPEED_API_KEYS_VIEWER`
  (comma-separated, `openssl rand -hex 32`) in `.env`, then restart the
  backend. Unset = open local mode (ADR-0009).
- Clients send `X-API-Key`; SSE streams accept `?api_key=` (browsers
  cannot set SSE headers). Viewer keys: reads only, `403` on mutations.
- Rotation = replace the env values + restart. There is no per-user
  identity — keys are deployment capabilities (see SECURITY.md).
- `WARPSPEED_RATE_LIMIT_PER_MINUTE` is a per-client token bucket;
  `0` disables. Expect `429` when exceeded.

## Observability

- **Metrics:** `GET /metrics` (Prometheus). Series: `warpspeed_runs_total`,
  `warpspeed_step_duration_seconds`, `warpspeed_gate_decisions_total`,
  `warpspeed_gate_wait_seconds`, `warpspeed_tokens_total`,
  `warpspeed_cost_usd_total`, `warpspeed_sse_connections`.
- **Dashboard:** `docker compose --profile observability up -d` adds
  Prometheus (:9090) scraping the backend and Grafana (:3001) with the
  committed WarpSpeed dashboard provisioned automatically
  (`docs/observability/`).
- **Traces:** set `WARPSPEED_OTLP_ENDPOINT` (e.g. Jaeger/OTel collector)
  to enable OTLP export; unset = tracing fully off and boot-safe.
- **Logs:** JSON lines with `run_id`/`step_id` correlation (`LOG_LEVEL`).

## Troubleshooting

| Symptom | Likely cause → fix |
|---|---|
| UI shows disconnect banner mid-run | SSE dropped. The UI reconnects with `Last-Event-ID` and replays exactly the missed events; if it persists, check the nginx proxy block (`proxy_buffering off`) and `SSE_HEARTBEAT_S` vs your proxy idle timeouts. |
| Gate still pending after restart | Normal — gates are persistent by design. Approve with the original token; if you lost it, reject via a fresh decision flow or cancel the run. Decisions return `409` if forged/replayed. |
| `applied=stored` on approve | Backend restarted between gate and decision; the decision is persisted+audit-logged. Click **Resume from checkpoint** in the banner. |
| `401`/`403` on API calls | Keys configured but missing/wrong role. Operator for mutations, viewer for reads. |
| `429` responses | Rate limit hit; raise `WARPSPEED_RATE_LIMIT_PER_MINUTE` or shed clients. |
| Run stuck `running` after deploy | Startup recovery marks uncheckpointed steps `interrupted`; call `POST /v1/runs/{id}/resume`. |
| Slow consumer warnings / `resync_required` in stream | A subscriber fell behind the bounded queue; it resyncs from the persisted event log automatically. Check client drain rate. |
| Postgres `DATABASE_URL` set but backend errors | Expected today: the live PG repository is deferred (ADR-0008) and the factory raises a named error. Unset it to use SQLite. |

## Upgrades

`git pull && docker compose up --build -d`. Schema migrations are Alembic
(`migrations/`, currently `0001_initial`); the SQLite store applies its
schema idempotently on boot for the single-file path. Tagged releases
publish `ghcr.io/gaganub/warpspeed-agent-dashboard-{backend,frontend}:vX.Y.Z`
images (see `.github/workflows/release.yml`).
