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

## Makeover (v3) — Phases 0–5, enterprise-grade pass

The makeover was scoped by a second audit pass in `docs/AUDIT.md` (gaps M1–M11,
commit `965b5c0`) with decisions ADR-0007…0011. DoD → command → actual output:

| DoD item | Command | Output (trimmed, actual) |
|---|---|---|
| Layered backend, no module-level mutable state, composition-only `main.py` | `mypy backend` · `ruff check backend scripts` | `Success: no issues found in 17 source files` · `All checks passed!` |
| Auth roles, rate limit, idempotency, metrics/OTel (Phase 1, `8a1c4be`) | `python3 -m pytest backend/tests -q` | 60 passed (incl. `test_security_observability.py`: viewer `403`, operator ok, bucket `429`, `Idempotency-Key` replay `200` same run, `/metrics` series) |
| Alembic from day one; Postgres deferred honestly (ADR-0008) | scratch-SQLite `alembic upgrade head` (Phase 1) | 6 tables + 2 indexes created; PG URL raises named `NotImplementedError` |
| Design tokens, both themes, zero raw hex in components (Phase 2, `0bf967a`) | `make hexgate` | `hex-gate clean (design tokens only)` (was 22 ad-hoc hex at audit) |
| Frontend gates | `npx tsc --noEmit` · `npx eslint src` · `npx prettier --check` · `npm test` · `npm run build` | all clean; Vitest **21 passed (7 files)**; build `460.41 kB JS / 152.76 kB gzip` |
| Playwright e2e + axe both themes | `npx playwright test` (sandbox Chromium) | **5 passed** (demo approve, demo reject, ⌘K palette, axe dark, axe light), **1 skipped** (recovery spec env-gated, see F10) |
| Kill/restart recovery through real processes | Phase-2 probe script against two sequential uvicorn processes | `SIGKILLed mid-gate → gates after restart: [('risk','pending')] → approve: stored → resume: 202 → final status: completed, checkpoints: 6, audit row with payload hash` |
| Benchmark N=30 median/IQR + canonical raw JSON (Phase 3, `cda8613`) | `python3 scripts/benchmark_dag.py` | 3-step 1.00× (203.7/203.6ms) · 5-step 1.75× (400.2/228.1) · 8-step 2.97× (784.9/264.4) · 12-step **3.63×** (1466.2/404.2, ceiling 4.74×); `benchmarks/results.json` == `docs/assets/dag_benchmark_results.json` |
| Load percentiles 1/10/50 concurrent | `python3 scripts/load_test.py` | 1: p50 3125ms · 10: p50 3164 p95 3169 p99 3169 · 50: p50 5572 p95 7805 p99 8002 (no failures) |
| Cost waterfall == committed total | `python3 scripts/make_cost_chart.py` | `committed $0.16993 across 6 steps` (chart asserts sum == run total; 39,300 tokens) |
| Animated DAG SVG from workflow data | `python3 scripts/make_dag_svg.py` | `critical 8800ms, sequential 13600ms, 1.55x, cycle 7.9s`; SMIL frames verified mid-run vs late-run by screenshot |
| Screenshots 1440×900 @2x both themes | `python3 scripts/capture_demo.py` | 4 PNGs at 2880×1800 (overview + gate, dark + light), visually verified |
| demo.gif ≤15s, <5MB | `python3 scripts/make_demo_gif.py` | `13 frames, 1519 KiB, approved=True` (≈6.5s at 500ms/frame) |
| Charts 300 DPI unified theme | PIL size/dpi probe | `3000x1680 @ 299.9994 dpi` (load/cost), `3300x1680` (speedup) |
| README flagship assets + link-clean (Phase 4) | local-link extractor over `README.md` | 49 local links, **0 missing**; banner.svg XML-valid, rendered and eyeballed |
| Ops: CI matrix, CodeQL, SBOM, release/GHCR, observability profile (Phase 5) | `yaml.safe_load` over all workflows/compose/templates · `make assets` | all YAML parses; `make assets` redraw is byte-identical for charts/SVGs; hex-gate clean; **Docker not run locally — see F9** |
| Coverage badge honest | `pytest --cov=backend --cov-report=json:coverage.json` + `scripts/coverage_badge.py` | `TOTAL 95%` → badge regenerated at 95% |

### Before → after (v3 column appended to the v2 table below)

| Metric | v2 | v3 (this makeover) |
|---|---|---|
| Backend tests / coverage | 49 tests, 95% | **60 tests, 95%** (gate ≥90%) |
| Frontend tests | 11 Vitest + 3 e2e, axe dark only | **21 Vitest + 5 Playwright + axe dark AND light** |
| API surface | 23 OpenAPI paths, no auth | **26 paths, operator/viewer API keys, 429 bucket, persisted idempotency, `/metrics`, opt-in OTel** |
| Workflows (Demo + Live) | 2 | **4** (diligence, support, incident-response, vendor-risk) |
| Colors in components | ad-hoc hex/slate classes | **0 raw hex (CI/Make hex-gate), token-driven dark+light** |
| Load evidence | none | **p50/p95/p99 at 1/10/50 concurrent via real HTTP API** |
| Secrets in tree/history | none | **none** (unchanged; gitleaks full-history in CI) |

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
- **F9 — Docker/compose not boot-tested in the authoring sandbox (still).** No Docker
  binary exists here (`docker: command not found`), so Phase 5's read-only rootfs /
  `cap_drop: ALL` / observability-profile compose changes are YAML-validated and
  reviewed, but the live boot proof is again the CI `e2e` job (compose stack +
  Playwright, now on node 20+22 matrix), which runs on GitHub after push. Watch that
  job's first run after this merge — treat a red e2e/stray-container failure as a
  Phase-5 follow-up, not a surprise.
- **F10 — Recovery Playwright spec is env-gated locally.** `e2e/recovery.spec.ts`
  shells out to `docker compose restart backend`, so it skips under `npm test`
  sandbox runs (reported as the 1 skipped). The identical flow (SIGKILL mid-gate →
  restart → same-token gate → `applied=stored` → resume → completed, audit hashed)
  was proven against real uvicorn processes in Phase 2 (table above); the spec
  itself runs in CI's compose job with `E2E_RESTART_BACKEND=1`.
- **F11 — Post-merge CI was red on `e84b9d9`; five root causes found and fixed.**
  The first main-branch CI/Pages runs after the v3 merge failed in 6 jobs. Causes:
  (1) `src/index.css` was not Prettier-clean under the *npm script* glob (css included) —
  the Phase-5 local check used a narrower glob; fixed by formatting.
  (2) Benchmark guard: `dag_runner -> repository -> settings -> pydantic` import chain
  vs a job installing only matplotlib — `ImportError` before any trial ran. Fixed properly
  by making the engine's `Settings` import `TYPE_CHECKING`-only (ADR-0007 layering);
  verified with an import-blocker simulation of the minimal job env (pass, 3.63x).
  (3) Security job referenced nonexistent `anchore/syft-action` (404 at job setup) —
  correct action is `anchore/sbom-action`.
  (4) Screenshots byte-diff is environment-fragile (Chromium/font builds differ between
  the authoring sandbox and GitHub runners) — replaced with regenerated-content checks
  (2880x1800 @2x, non-blank); SVGs remain byte-diffed, chart PNGs remain guarded by
  JSON parity + threshold job + DPI/content asserts.
  (5) Pages deploy: `configure-pages` 404 because no Pages site existed — added
  `enablement: true`. E2E compose boot also failed; nginx writable paths were moved to
  `/tmp` + stdout/stderr for the read-only rootfs and the boot step now emits
  `::error::` annotation diagnostics (container ps + logs) on failure so the next
  failure is readable from the annotations API alone.
- **F12 — Mermaid rendering repaired.** GitHub failed to parse the failure-paths
  sequence diagram (last line: `409 Conflict — gate stays pending; expired gates
  auto-reject` — semicolon/em-dash punctuation in messages). Flowchart labels are now
  all double-quoted `["..."]`; sequence messages are plain ASCII words with no
  semicolons, colons, parentheses or arrows in bodies. Verified live on the rendered
  README after push.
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
