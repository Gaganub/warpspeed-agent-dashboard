# ADR-0005: Cost accounting — idempotent commit, separate attempt ledger

- **Status:** accepted · **Context:** v1 recorded cost only on success, with no
  lock and no dedup: retries were free, resumes could double-bill (G2).
- **Options:** (a) bill attempts only; (b) bill committed step once, track
  attempts separately; (c) bill everything (attempts + commit).
- **Decision:** (b)+(c) made explicit: `record()` commits a step's cost
  **exactly once** (idempotency key = step_id; replays return the existing
  entry), while `record_attempt()` appends per-attempt usage (including failed
  attempts, at declared token counts) to a separate ledger. Run summary
  exposes `committed_usd` (== Σ step costs, exact) and `attempt_usd`.
  Lock-protected for worker-thread callers.
- **Consequences:** budget alerts key off committed cost; providers that bill
  per-call are represented by the attempt ledger. Pricing table is dated
  (`docs/COST_MODEL.md`, `PRICES_AS_OF`).
