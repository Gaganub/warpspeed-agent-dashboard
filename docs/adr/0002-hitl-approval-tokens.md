# ADR-0002: Human-in-the-loop gates — single-use tokens, expiry, audit log

- **Status:** accepted · **Context:** v1 gate = one shared `asyncio.Event`;
  any caller could approve any gate, repeatedly, with no record (G3, G7).
- **Options:** (a) session/auth system (overkill, needs users); (b) per-gate
  random single-use token bound to (run_id, step_id), persisted hashed in the
  store, consumed atomically on decision; (c) signed JWT gates — adds key
  management for no gain at this scale.
- **Decision:** (b). `approval_required` carries the token (the SSE channel is
  the operator channel; over non-loopback deployments this API must sit behind
  auth — see Limitations). Decision consumes the token in a transaction
  (replay ⇒ 409). Gates expire (`approval_expiry_s`, default 300 s in API runs,
  none in engine unit tests unless set) → auto-reject. Every decision appends
  to an append-only `audit_log` with actor, timestamps, token hash and payload
  hash (SHA-256) — tamper-evident, surfaced at `GET /v1/runs/{id}/audit`.
- **Consequences:** gates survive restart because the token row is in SQLite;
  a restarted runner re-emits `approval_required` with the *same* token.
  Frontend must echo the token — stale-gate approval becomes impossible.
