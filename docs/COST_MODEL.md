# Cost model

Per-step token & USD accounting (`backend/engine/cost_tracker.py`, ADR-0005).
Pricing table is **dated** so every number in the UI/README is reproducible
against a stated snapshot; update `PRICES_AS_OF` + this file together.

**Prices as of 2026-01-15** (public list prices, USD per 1M tokens):

| Model | Input | Output |
|---|---|---|
| gpt-4o | $2.50 | $10.00 |
| gpt-4o-mini | $0.15 | $0.60 |
| claude-sonnet | $3.00 | $15.00 |
| claude-haiku | $0.25 | $1.25 |
| gemini-flash | $0.075 | $0.30 |
| tool / unknown | $0.00 | $0.00 |

## Semantics (tested in `backend/tests/test_state_and_cost.py` + `test_dag_runner.py`)

- **Committed cost** — a step's cost counts **exactly once**, keyed by
  `step_id`. Replays/resumes return the existing entry (idempotent): a
  checkpoint-replayed step never double-bills.
- **Attempt ledger** — every attempt (including failed/timed-out/cancelled)
  records declared input/output tokens separately. Providers bill per call;
  failed attempts are therefore *visible*, not silently $0.
- **Rollup exactness** — run `committed_usd` equals the sum of per-step
  committed costs to 1e-9 (asserted in tests). `total_usd`/`total_tokens`
  are the committed figures (back-compat names).
- Token counts in Demo Mode and default backend steps are **declared**
  (`approx_input_tokens`/`approx_output_tokens` on the workflow step) —
  the dashboard labels them as such; a real tool integration would report
  measured usage per attempt at the same call sites.

Regenerate/verify: `python -m pytest backend/tests/test_state_and_cost.py -q`
