# ADR-0010: Prometheus metrics + optional OpenTelemetry, JSON logs stay

## Context
AUDIT M3: structured JSON logs existed with run_id/step_id correlation, but there were
no metrics or traces, while the product's KPIs (latency, tokens, cost, gate wait, SSE
connections) are exactly what operators graph.

## Options
1. Logs only + `grep` — insufficient for SLOs.
2. prometheus_client exposition + optional OTel SDK (chosen).
3. Full OTel-only (metrics via OTLP) — forces a collector on every deployment; rejected.

## Decision
- `backend/observability.py` registers: `warpspeed_runs_total{status}`,
  `warpspeed_step_duration_seconds{status}` histogram,
  `warpspeed_gate_decisions_total{decision}`, `warpspeed_gate_wait_seconds` histogram,
  `warpspeed_tokens_total`, `warpspeed_cost_usd_total`,
  `warpspeed_sse_connections` gauge; endpoints instrumented from the SSE broadcaster
  and approve handler (no engine changes).
- `GET /metrics` (Prometheus text). Auth: viewer+ when keys configured.
- Tracing: when `WARPSPEED_OTLP_ENDPOINT` is set **and** the optional
  `opentelemetry-*` packages are installed, FastAPI auto-instrumentation is enabled;
  otherwise a no-op with a debug log. Guarded import — tracing must never crash boot.
- Compose `observability` profile: Jaeger + Prometheus + Grafana with a committed
  dashboard JSON (`docs/observability/grafana-dashboard.json`).

## Consequences
Metrics work with zero config; tracing is opt-in. Cardinality is bounded (status/decision
labels only — no run_id labels). Prometheus/Grafana/Jaeger are profile-gated so the
default `docker compose up` stays two containers.
