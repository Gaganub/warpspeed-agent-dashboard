# ADR-0004: Failure semantics — continue-independent-branches; gather, not TaskGroup

- **Status:** accepted · **Context:** when a step exhausts retries, what happens
  to the rest of the graph? Python 3.11 `asyncio.TaskGroup` cancels *all*
  siblings on first exception (fail-fast). `gather(return_exceptions=True)`
  isolates failures per branch.
- **Options:** (a) fail-fast — simple, matches CI pipelines, but one flaky
  research agent torpedoes a 40-step diligence run and wastes paid tokens
  already spent on siblings; (b) continue-independent-branches — dependents of
  the failed step are `skipped`, independent branches finish, run ends
  `failed` with a precise per-step account; (c) hybrid threshold policy —
  premature complexity.
- **Decision:** (b), implemented explicitly (level executes all runnable steps
  via `gather(return_exceptions=True)`; skip propagation is dataflow-driven,
  not exception-driven). Tests assert the chosen path *and* that fail-fast is
  absent (sibling of a failed step still completes). Cancellation is the one
  fail-fast path — explicit operator cancel tears down everything (G4).
- **Consequences:** partial results are valuable in diligence/agent workflows;
  the cost is a run can end `failed` after doing most of its work — reflected
  honestly in run status + cost ledger.
