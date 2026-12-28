# ADR-0009: API-key auth with roles, rate limiting, idempotent run creation

## Context
AUDIT M1/M2: the API had no authn/authz, no rate limit, and POST /v1/runs was not
idempotent — a retried request creates (and "pays" for) a second run.

## Options
1. Always-on auth with mandatory keys — breaks zero-config local/Demo experience and
   every existing test.
2. Keys via env; auth enforced only when keys are configured (chosen). Fail-open by
   config absence, fail-closed once configured; startup logs a loud warning when disabled.
3. OAuth2/JWT — correct for multi-tenant SaaS, disproportionate here (no user store).

## Decision
- Settings: `WARPSPEED_API_KEYS_OPERATOR`, `WARPSPEED_API_KEYS_VIEWER` (comma-separated).
- `X-API-Key` header. Roles: **viewer** = GET only; **operator** = all methods.
  No key/invalid key → 401; wrong role → 403. `/v1/health` stays open for liveness.
- SSE: browser `EventSource` cannot set headers, so `GET /events` also accepts
  `?api_key=` (query). Risk documented in SECURITY.md; header preferred where possible.
- Rate limiting: per-client token bucket (key → IP fallback), `WARPSPEED_RATE_LIMIT_PER_MINUTE`
  (default 600; 0 disables). Exceeding → HTTP 429 JSON.
- Idempotency: `Idempotency-Key` header (or body field) on POST /v1/runs; persisted in
  `idempotency_keys`; replay returns the original run descriptor with HTTP 200 instead of
  creating a duplicate. Keys are scoped globally (first writer wins).

## Consequences
Zero-config demo unchanged; production can set two env vars to get role separation.
In-memory rate limiter is per-process (documented); multi-replica deployments need a
shared store — noted in SECURITY.md non-goals.
