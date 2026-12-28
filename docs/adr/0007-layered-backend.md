# ADR-0007: Layered backend (domain / engine / api / settings), composition-only main

## Context
`backend/main.py` (488 lines) mixed env parsing, logging setup, workflow fixtures,
Pydantic schemas, SSE fan-out, and every route. Imports in tests reach into
`backend.main` for `fanout`, coupling tests to the wiring file.

## Options
1. Leave monolith; add features in place — fastest, deepens M4.
2. Layered split with compatibility re-exports (chosen).
3. Full rewrite with new package name — breaks every import/test/CI path for no
   behavioural gain.

## Decision
- `backend/settings.py` — pydantic-settings `Settings`; the only place env is read.
- `backend/domain/models.py` — `DAGNode` (pure data, zero I/O).
- `backend/domain/workflows.py` — built-in workflow definitions (data only).
- `backend/engine/` — scheduler, checkpoint store (repository), cost tracker (unchanged
  semantics; `DAGNode` re-exported from `dag_runner` for compatibility).
- `backend/api/` — `deps.py` (DI), `schemas.py`, `sse.py` (fanout/format),
  `routers.py` (all `/v1` endpoints).
- `backend/observability.py` — JSON logging, Prometheus metrics, optional OTel tracing.
- `backend/main.py` — composition only: build settings/store, middleware, routers,
  lifespan recovery. `create_app(store, heartbeat_s, subscriber_queue_max, settings)`
  keeps its previous signature so existing tests/uvicorn entry (`backend.main:app`)
  keep working.

## Consequences
Tests import internals from stable paths (`backend.main.fanout` re-exported).
New features (auth, rate-limit, metrics) land in `api/`/`observability.py` instead of
growing the monolith. Slight import indirection accepted.
