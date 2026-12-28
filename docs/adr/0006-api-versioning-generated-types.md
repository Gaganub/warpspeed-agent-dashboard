# ADR-0006: API versioning + generated frontend types

- **Status:** accepted · **Context:** v1 API unversioned (`/api/...`) with
  hand-mirrored TS types that drift silently (G13).
- **Options:** (a) keep ad-hoc paths; (b) `/v1/...` canonical + legacy `/api`
  aliases for one release; (c) GraphQL — rejected, REST+SSE fits the contract.
- **Decision:** (b). OpenAPI exported to `docs/openapi.json` by
  `scripts/export_openapi.py`; `scripts/gen_frontend_types.py` generates
  `frontend/src/api-types.ts` from it; CI regenerates and fails on diff.
  Structured JSON logs carry `run_id`/`step_id` correlation throughout.
- **Consequences:** contract changes are reviewable diffs in two committed
  artifacts; hand-written `types.ts` now only holds UI-layer types.
