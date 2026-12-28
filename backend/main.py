"""WarpSpeed Agent Dashboard API — composition root (ADR-0007).

Run:  uvicorn backend.main:app --port 8000        (docs at /docs)

This module only wires settings → repository → context → middleware/routers.
Business logic lives in `backend.domain` (models/workflows), `backend.engine`
(scheduler/store/cost) and `backend.api` (schemas/SSE/security/deps/routers);
cross-cutting observability lives in `backend.observability`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

from backend.api.deps import AppContext
from backend.api.routers import build_router
from backend.api.security import SecurityMiddleware, warn_if_auth_disabled
from backend.api.sse import fanout  # re-exported for tests (historical import path)
from backend.engine.repository import get_repository
from backend.engine.state_store import StateStore
from backend.observability import BANNER, JsonFormatter, configure_logging, setup_tracing
from backend.settings import Settings, get_settings

__all__ = ["app", "create_app", "fanout", "JsonFormatter", "configure_logging"]


def create_app(store: StateStore | None = None, heartbeat_s: float | None = None,
               subscriber_queue_max: int | None = None,
               settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)
    state_store: StateStore = store or get_repository(cfg)
    heartbeat = cfg.sse_heartbeat_s if heartbeat_s is None else heartbeat_s
    queue_max = cfg.subscriber_queue_max if subscriber_queue_max is None else subscriber_queue_max
    ctx = AppContext(settings=cfg, store=state_store, heartbeat_s=heartbeat,
                     subscriber_queue_max=queue_max)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        # Startup recovery: runs gated when the process died return to
        # awaiting_approval; other in-flight runs are marked interrupted.
        for gate in state_store.pending_gates():
            meta = state_store.get_run_meta(gate["run_id"])
            if meta and meta["status"] not in ("completed", "failed"):
                state_store.set_run_status(gate["run_id"], "awaiting_approval")
        for run in state_store.list_runs(limit=1000):
            if run["status"] == "running":
                state_store.set_run_status(run["run_id"], "interrupted")
        from backend.observability import LOGGER
        LOGGER.info("startup recovery complete", extra={"run_id": "", "step_id": ""})
        LOGGER.info(BANNER.strip(), extra={"run_id": "", "step_id": ""})
        yield

    app = FastAPI(
        title="WarpSpeed Agent Dashboard API",
        description="Multi-step agent workflow orchestration & observability — "
                    "Lightspeed India Warpspeed '25. Control-plane build: persisted "
                    "checkpoints, token gates, SSE replay.",
        version="2.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(SecurityMiddleware, settings=cfg)
    app.add_middleware(
        CORSMiddleware, allow_origins=cfg.cors_origin_list, allow_credentials=False,
        allow_methods=["*"], allow_headers=["*"],
    )

    router = build_router(ctx)
    app.include_router(router, prefix="/v1")
    app.include_router(router, prefix="/api")  # legacy alias, one release

    @app.get("/health")
    def root_health() -> dict:
        return {"status": "ok", "service": "warpspeed-agent-dashboard",
                "runs_tracked": len(ctx.records)}

    @app.get("/metrics")
    def root_metrics() -> Response:
        from backend.observability import METRICS_CONTENT_TYPE, metrics_payload
        return Response(content=metrics_payload(), media_type=METRICS_CONTENT_TYPE)

    setup_tracing(app, cfg.otlp_endpoint)
    warn_if_auth_disabled(cfg)
    app.state.context = ctx
    app.state.settings = cfg
    return app


app = create_app()
