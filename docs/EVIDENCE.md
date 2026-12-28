# Evidence map — every DoD item → command → actual output

This file maps each Definition-of-Done item from the refactor mission (Phases 0–6) to the
committed artifact that proves it and the exact command that reproduces the result.
Outputs below are **trimmed actual outputs** captured during the run — not paraphrases.
Failures and unresolved items are listed explicitly at the end; nothing here is presented
as done that isn't.

**Environment note (honest):** the authoring sandbox had no Docker daemon and no ffmpeg.
Container builds are therefore proven by CI (`.github/workflows/ci.yml` e2e job boots the
compose stack), not locally. The demo GIF is assembled with Pillow from real Playwright
frames instead of ffmpeg. Local Playwright used a bundled Chromium
(`PLAYWRIGHT_CHROMIUM_PATH=/tmp/chromium`); the committed scripts/CI use standard
Playwright installs.

---

## Phase 0 — Audit & ADRs

| DoD item | Artifact | Command | Output |
|---|---|---|---|
| Audit of v1 weaknesses (G1–G20) | `docs/AUDIT.md` | `git show 1a7b604:docs/AUDIT.md` | 20 findings G1–G20 with severity + fix phase |
| Explicit decision records | `docs/adr/0001`–`0006` | `ls docs/adr` | `0001-sqlite-wal-checkpointing.md` … `0006-v1-api-and-generated-types.md` |

Commits: `1a7b604` (Phase 0).

## Phase 1 — Engine correctness

| DoD item | Proof (test) | Command | Output |
|---|---|---|---|
| SQLite WAL / fsync checkpointing; simulated process-death resume; only uncommitted step re-runs | `test_crash_kill_resume_subprocess`, `test_sqlite_store_roundtrip_and_persistence`, `test_checkpoint_resume_skips_completed` | `python -m pytest backend/tests/test_dag_runner.py backend/tests/test_state_and_cost.py -q` | included in `49 passed` (below) |
| Run isolation, 20 concurrent runs, exact per-run cost | `test_twenty_concurrent_runs_isolated` | same suite | pass |
| Per-step timeout; real cancellation teardown (not fake-flag) | `test_per_step_timeout_retries_then_fails`, `test_task_cancellation_tears_down_cleanly`, `test_cancel_marks_cancelled_not_failed_and_isolates` | same suite | pass |
| Hypothesis property tests: topological invariants, exact cycle reporting, diamond single-execution | `test_hypothesis_topological_invariants`, `test_hypothesis_cycles_rejected_with_path`, `test_cycle_error_names_exact_cycle`, `test_diamond_shared_ancestor_executes_once` | same suite | pass |
| Jittered retries, seeded clock, no real sleeps | `test_bounded_retries_full_jitter_seeded_no_real_sleep` | same suite | pass |
| Explicit failure semantics (ADR) + implementation/tests | `docs/adr/0004-failure-semantics.md`, `test_continue_independent_branches_on_failure`, `test_gate_rejection_skips_downstream` | `cat docs/adr/0004-failure-semantics.md` | ADR-0004 + gate/failure tests pass |

Suite result (all backend tests, final Phase 6 run):

```
$ python -m pytest backend/tests
49 passed, 1 warning in 6.90s
```

Commits: `0590d0a` (Phase 1).

## Phase 2 — Human-in-the-loop gates

| DoD item | Proof (test) | Output |
|---|---|---|
| Persistent gates across restart | `test_gate_survives_runner_restart_same_token`, `test_restart_recovers_gate_and_resume_completes` | pass (same token after restart, run completes 4/4) |
| Single-use approval tokens bound to run+step | `test_gate_token_single_use_and_audit`, `test_gate_consume_matrix`, `test_gate_token_required_single_use_and_reject_path` | pass (forged token → 409, gate stays pending; replay rejected) |
| Clean downstream rejection | `test_gate_rejection_skips_downstream` | pass (downstream `skipped`, run terminates cleanly) |
| Configurable gate expiry / auto-reject | `test_gate_expiry_auto_rejects_and_audits`, `test_gate_expiry_boundary` | pass (`approval_expiry_s`, expiry audited) |
| Append-only audit log with payload hash, surfaced in UI | `test_audit_append_only_survives_clear`; `GET /v1/runs/{id}/audit`; `ExecutionTraceLog` renders `approval_applied` + hash lines | pass; audit survives `clear_run` |

Commits: `c272367` (Phases 2+3).

## Phase 3 — SSE / API hardening

| DoD item | Proof (test) | Output |
|---|---|---|
| `/v1` versioning (canonical) + `/api` legacy alias | `docs/openapi.json` — 23 paths (`/v1/*` + `/api/*` mirrors) | `Wrote docs/openapi.json (23 paths)`, no drift on regen |
| Persisted event IDs; `Last-Event-ID` exactly-once ordered resume | `test_sse_last_event_id_replay_exactly_once` (TestClient), `test_sse_reconnect_last_event_id_real_server` (real uvicorn subprocess, heartbeat observed) | pass |
| Heartbeat | `SSE_HEARTBEAT_S` env (default 15) in `backend/main.py`; asserted in real-server test | pass |
| Slow-consumer handling, leak-free teardown | `test_fanout_slow_consumer_resync_marker` (bounded queue → backlog dropped + `resync_required`, producer never blocks) | pass — see Failures note F4 |
| Structured JSON logs with correlation IDs | `test_json_formatter_includes_exception`; every log line carries `run_id`/`step_id` | pass |
| Committed `docs/openapi.json` + generated frontend types + CI drift check | `scripts/export_openapi.py`, `scripts/gen_frontend_types.py` → `frontend/src/api-types.ts`; CI `backend` job regenerates + `git diff --exit-code` | regen produces **no diff** (verified locally) |
| `/v1/runs` history | `test_run_auto_approve_completes_and_history` | pass |

Commits: `c272367` (Phases 2+3).

## Phase 4 — Frontend

| DoD item | Proof | Command | Output |
|---|---|---|---|
| Vitest/RTL tests for all four components (+ ErrorBoundary) | `frontend/src/components/*.test.tsx` ×5 | `cd frontend && npm test` | `Test Files 5 passed (5)` / `Tests 11 passed (11)` |
| Playwright e2e in CI flow; gate approve + reject paths | `frontend/e2e/demo.spec.ts` | `npx playwright test` | `3 passed (15.1s)` incl. `demo mode: streams, retries, gates, approves, completes` and `rejecting the gate skips downstream safely` |
| Backend kill/restart reconnect (e2e-adjacent) | `backend/tests/test_sse_real_server.py` (real uvicorn subprocess disconnect/reconnect) | pytest suite | pass |
| Loading/empty/error/disconnected states; keyboard/ARIA; axe clean | `frontend/e2e/axe.spec.ts`; DAG keyboard nav (Tab/Enter, ←/→); SSE-disconnect banner in `App.tsx` | playwright | `axe: no serious or critical violations on the dashboard` |
| ESLint strict + Prettier | `npm run lint`, `prettier --check` | | `All matched files use Prettier code style!` |
| Adversarial Demo Mode paths | demo `technical` step fails attempt 1, succeeds on jittered retry; reject path covered by e2e | playwright | pass |

Commits: `12b45b7` (Phase 4).

## Phase 5 — Measurement

| DoD item | Proof | Command | Output |
|---|---|---|---|
| N≥30 trials, median/IQR, raw JSON committed | `scripts/benchmark_dag.py`, `docs/assets/dag_benchmark_results.json` (`trials_per_configuration: 30`) | `python scripts/benchmark_dag.py` | see table below |
| Critical-path / Amdahl bound | `amdahl_ceiling_speedup` per config in raw JSON + chart overlay | same | 5-step 1.75× vs ceiling 1.77×; 8-step 2.96× vs 3.00×; 12-step 3.63× vs 4.74× |
| Fan-out widths 1/3/6/10 | configurations `3-step`, `5-step`, `8-step`, `12-step (wide)` | same | IQR ≤ 1.2 ms everywhere |
| 300-DPI chart PNG | `docs/assets/dag_parallel_speedup.png` | `--from-json` redraw verified | chart regenerated from committed JSON |
| Dated cost model | `docs/COST_MODEL.md`, `PRICES_AS_OF = "2026-01-15"` in `cost_tracker.py` | `grep PRICES_AS_OF backend/engine/cost_tracker.py` | present |
| Retry-safe cost accounting tests | `test_cost_commit_is_idempotent_no_double_bill`, `test_attempt_ledger_records_failures_separately`, `test_retry_recovers_and_attempt_ledger_bills_both_attempts` | pytest | pass |
| CI regression guard | `benchmark_threshold.json` (widest ≥ 1.5×) + CI `benchmark-guard` job | `python scripts/benchmark_dag.py --check` | `threshold check: widest median speedup 3.62x >= 1.5x → PASS` (fresh 7-trial rerun; committed N=30 says 3.63×) |

Benchmark table (committed N=30 JSON, medians):

| Config | Fan-out | Sequential | Parallel | Speedup | Ceiling |
|---|---|---|---|---|---|
| 3-step | 1 | 204.2 ms (IQR 0.4) | 204.3 ms (IQR 0.6) | 1.00× | 1.00× |
| 5-step | 3 | 400.3 ms (IQR 0.5) | 228.2 ms (IQR 0.4) | 1.75× | 1.77× |
| 8-step | 6 | 785.4 ms (IQR 0.7) | 265.1 ms (IQR 1.2) | 2.96× | 3.00× |
| 12-step (wide) | 10 | 1466.7 ms (IQR 0.6) | 404.6 ms (IQR 0.4) | 3.63× | 4.74× |

**Before/after:** v1 README quoted “1.67× / 2.80×” from an unstored single run. The v2
numbers above are N=30 medians with raw trials committed; the v1 figures are superseded,
not reproduced.

Commits: `d1e7837` (Phase 5).

## Phase 6 — Ship-ability

| DoD item | Proof | Command | Output |
|---|---|---|---|
| ruff clean | `pyproject.toml` [tool.ruff] (E,F,I,B,UP,SIM) | `ruff check backend scripts` | `All checks passed!` |
| mypy strict clean | `pyproject.toml` [tool.mypy] strict, py311 | `mypy backend/engine backend/main.py` | `Success: no issues found in 5 source files` |
| Coverage ≥90% | `scripts/coverage_badge.py` → `docs/assets/coverage.svg`; CI gate | `pytest --cov=backend` | `TOTAL 980 stmts, 48 missed, 95%` (badge: **95%**) |
| Security scans run: pip-audit | CI `security` job (artifact) + local run | `pip-audit -r backend/requirements.txt` | `Found 1 known vulnerability` — pillow `CVE-2026-137940`, **no fix version published**; see F1 |
| Security scans run: npm audit | CI `frontend` job (artifact, continue-on-error) + local run | `cd frontend && npm audit` | 14 findings (3 critical / 2 high / 9 moderate), **all dev-tooling trees**; see F2 |
| Security scans run: gitleaks / secrets | CI `security` job (full-history gitleaks) + local history scan | `git log --all -p \| grep -E 'sk-…\|AKIA…\|PRIVATE KEY\|ghp_…'` | **no hits** in tree or full history (only synthetic fixture `partner@x.io` in a component test) |
| Dependabot | `.github/dependabot.yml` (pip/npm/actions/docker, weekly) | — | committed |
| Screenshot drift CI | CI `shots-drift` job regenerates + `git diff` on the two PNGs | `python scripts/capture_demo.py` | regenerated 1440×900 shots committed (see F3 for a bug found & fixed here) |
| GitHub Pages live zero-key demo | `.github/workflows/pages.yml` (`VITE_BASE=/warpspeed-agent-dashboard/`) | `VITE_BASE=/warpspeed-agent-dashboard/ npm run build` | `src="/warpspeed-agent-dashboard/assets/index-*.js"` ✓; goes live on merge to `main` (F5) |
| Hardened containers | `backend/Dockerfile` (non-root uid 10001, slim-bookworm pinned, `/data` volume, healthcheck, runtime-only deps), `frontend/Dockerfile` (multi-stage → nginx static, non-root), `docker-compose.yml` | CI e2e job builds compose stack | not locally verifiable in sandbox (F6) |
| LICENSE MIT, `.env.example`, Makefile, pre-commit, CHANGELOG, CONTRIBUTING | repo root files | `ls` | all committed |
| Demo GIF / animated asset | `scripts/make_demo_gif.py`, `docs/assets/demo.gif` | `python scripts/make_demo_gif.py` | `Wrote docs/assets/demo.gif (13 frames, 1348 KiB, approved=True)` — real run incl. settled gate dialog + approval |
| README: failure-path diagram + honest limitations | `README.md` (mermaid `sequenceDiagram` crash/restart/SSE/gate paths; “Known limitations” section) | — | committed |

Frontend checks (final run):

```
$ npm run typecheck      # tsc --noEmit — clean (after @types/node fix, F7)
$ npm run lint           # eslint src — clean
$ npx prettier --check "src/**/*.{ts,tsx}" "*.config.ts"
All matched files use Prettier code style!
$ npm test               →  Tests 11 passed (11)
$ npx playwright test    →  3 passed (15.1s)
```

Commits: `755f2c2` (Phase 6a), Phase 6b (this file, README v2, regenerated visuals).

---

## Explicit failures & unresolved items

- **F1 — pip-audit: 1 unfixed transitive CVE.** `pillow 13.0.0  CVE-2026-137940` with no
  fix version published in the index at scan time (13.0.0 is the latest available).
  Pillow is used only by benchmark/GIF tooling; the backend runtime image installs only
  `fastapi/uvicorn/pydantic` and is unaffected. CI uploads the report as an artifact
  (`continue-on-error`) rather than hiding it. Re-run: `pip-audit -r backend/requirements.txt`.
- **F2 — npm audit: 14 dev-tooling findings.** Critical/highs are in `vite`/`vitest`/
  `tinypool`/`jsdom`/`parse5` trees (dev servers/test runners — none ship in the built
  static bundle). `npm audit fix` changed nothing locally; fixes require major-version
  bumps. Tracked via Dependabot; CI uploads the report. Not waived silently — visible in
  the `frontend` job artifacts.
- **F3 — Screenshot script bug found & fixed in Phase 6b.** `capture_demo.py` waited on
  text `Human-in-the-Loop Approval Gate`, which also matches the DAG footer
  (“…= human-in-the-loop approval gate”) case-insensitively — so `trace_inspector.png`
  was being captured *before* the gate appeared. Fixed to wait on
  `get_by_role("dialog", name="Human approval gate")`; regenerated shots verified visually
  (gate dialog with payload + Approve/Reject).
- **F4 — Slow-consumer SSE test via TestClient was nondeterministic** (buffered transport
  never deterministically stalls mid-stream). Abandoned that approach; the overflow logic
  was extracted to a module-level `fanout()` in `backend/main.py` and tested directly and
  deterministically (`test_fanout_slow_consumer_resync_marker`).
- **F5 — GitHub Pages not live until merge to `main`.** The workflow triggers on push to
  `main`; this branch is PR #1. The `VITE_BASE` build is verified locally (above), but the
  public URL <https://gaganub.github.io/warpspeed-agent-dashboard/> only serves after merge.
- **F6 — Docker not exercised in the authoring sandbox** (no container runtime). Dockerfiles/
  compose are committed and YAML/config-reviewed; the CI `e2e` job builds and boots the
  stack on every push — that is the proof path, not a local run.
- **F7 — Phase 6a broke `tsc`** (`process.env` in `vite.config.ts` without Node types).
  Fixed in 6b by adding `@types/node` devDependency; typecheck/lint/prettier/vitest/
  playwright all re-run green after the fix.
- **F8 — v1 benchmark figures (1.67×/2.80×) superseded.** They came from a single
  unstored run; v2 reports N=30 medians with committed raw JSON (3.63× widest). The old
  numbers are not reproducible and are no longer claimed.

## Before → after summary

| Metric | v1 (Warpspeed ’25) | v2 (this refactor) |
|---|---|---|
| Backend tests | 9 | **49** (incl. Hypothesis properties, real-server SSE, subprocess crash-kill) |
| Backend coverage | unmeasured | **95%** (CI gate ≥90%, badge committed) |
| Frontend tests | 0 | **11 Vitest/RTL + 3 Playwright e2e + axe clean** |
| Benchmark | single-run claims 1.67×/2.80× | **N=30 median/IQR + raw JSON; 3.63× widest vs 4.74× Amdahl ceiling; CI guard** |
| Crash safety | in-memory checkpoints | **SQLite WAL + fsync; subprocess kill/resume test; startup recovery** |
| HITL gates | in-memory flag | **persistent single-use tokens, expiry, append-only audit with payload hash** |
| SSE | no replay | **persisted `seq`, `Last-Event-ID` exactly-once, heartbeat, slow-consumer `resync_required`** |
| API contract | hand-written | **`/v1` + committed `openapi.json` (23 paths) + generated TS types, CI drift check** |
| Lint/types | none configured | **ruff clean, mypy strict clean, eslint + prettier clean** |
| Security scans | none | **gitleaks (full history) + pip-audit + npm audit in CI; findings in F1/F2** |
