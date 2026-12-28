"""Observability: structured JSON logs, Prometheus metrics, optional tracing.

Kept dependency-light at import time: prometheus_client is a hard dependency
(metrics are core), OpenTelemetry is imported lazily and only when an OTLP
endpoint is configured — tracing must never crash boot (ADR-0010).
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

LOGGER = logging.getLogger("warpspeed.api")

BANNER = r"""
 ╔══════════════════════════════════════════════════════════════════╗
 ║  W A R P S P E E D   A G E N T   D A S H B O A R D               ║
 ║  multi-agent execution control plane · Warpspeed '25            ║
 ╚══════════════════════════════════════════════════════════════════╝
"""


# ---------------------------------------------------------------------------
# Structured JSON logging (run_id/step_id correlation)
# ---------------------------------------------------------------------------
class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "run_id": getattr(record, "run_id", ""),
            "step_id": getattr(record, "step_id", ""),
        }
        if record.exc_info and record.exc_info[0] is not None:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)


# ---------------------------------------------------------------------------
# Prometheus metrics (bounded cardinality: status/decision labels only)
# ---------------------------------------------------------------------------
RUNS_TOTAL = Counter("warpspeed_runs_total", "Finished runs by terminal status", ["status"])
STEP_DURATION = Histogram(
    "warpspeed_step_duration_seconds", "Step execution duration (completed steps)",
    ["status"], buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30))
GATE_DECISIONS = Counter("warpspeed_gate_decisions_total", "Gate decisions by outcome", ["decision"])
GATE_WAIT = Histogram(
    "warpspeed_gate_wait_seconds", "Time from gate raised to decision",
    buckets=(0.1, 0.5, 1, 5, 30, 60, 300, 900))
TOKENS_TOTAL = Counter("warpspeed_tokens_total", "Committed tokens (completed steps only)")
COST_USD_TOTAL = Counter("warpspeed_cost_usd_total", "Committed USD (completed steps only)")
SSE_CONNECTIONS = Gauge("warpspeed_sse_connections", "Live SSE subscribers")


def metrics_payload() -> bytes:
    return generate_latest()


METRICS_CONTENT_TYPE = CONTENT_TYPE_LATEST


def record_step_event(event: dict[str, Any]) -> None:
    """Observe a scheduler event for metrics. Never raises."""
    try:
        etype = event.get("type")
        if etype == "step_completed":
            STEP_DURATION.labels(status="completed").observe(float(event.get("latency_ms", 0)) / 1000.0)
            TOKENS_TOTAL.inc(float(event.get("tokens") or 0))
        elif etype == "step_failed":
            STEP_DURATION.labels(status="failed").observe(0.0)
    except Exception:  # metrics must never break execution
        LOGGER.debug("step metric skipped", extra={"run_id": str(event.get("run_id", "")), "step_id": ""})


# ---------------------------------------------------------------------------
# Optional OpenTelemetry tracing (OTLP), guarded (ADR-0010)
# ---------------------------------------------------------------------------
def setup_tracing(app: Any, endpoint: str | None) -> bool:
    """Enable FastAPI auto-instrumentation when configured + deps present."""
    if not endpoint:
        LOGGER.debug("tracing disabled (WARPSPEED_OTLP_ENDPOINT unset)",
                     extra={"run_id": "", "step_id": ""})
        return False
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        LOGGER.warning("WARPSPEED_OTLP_ENDPOINT set but opentelemetry packages missing; "
                       "tracing disabled", extra={"run_id": "", "step_id": ""})
        return False
    provider = TracerProvider(resource=Resource.create({"service.name": "warpspeed-agent-dashboard"}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app)
    LOGGER.info("opentelemetry tracing enabled", extra={"run_id": "", "step_id": ""})
    return True
