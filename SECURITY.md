# Security policy

## Supported versions

| Version | Supported |
|---|---|
| `main` (latest) | ✅ fixes land here first |
| Tagged releases (`v*`) | ✅ latest tag only |
| Older tags | ❌ upgrade to `main` |

## Reporting a vulnerability

Please **do not open a public issue**. Use GitHub's private vulnerability
reporting: <https://github.com/Gaganub/warpspeed-agent-dashboard/security/advisories/new>
(or the Security → Report a vulnerability flow on the repository).

Include: affected component (engine / API / frontend / containers), a minimal
reproduction, impact assessment, and any suggested fix. We aim to acknowledge
within a few days and to ship a fix or a mitigation plan promptly after
confirmation. Coordinated disclosure is appreciated; credit is given in the
fix commit unless you prefer otherwise.

## Security posture (what exists today)

- **Secrets only via environment.** API keys (`WARPSPEED_API_KEYS_OPERATOR` /
  `WARPSPEED_API_KEYS_VIEWER`) are read from env, never committed; CI runs
  gitleaks over full history. Demo Mode is keyless by design and uses purely
  synthetic data.
- **AuthN/Z.** When keys are configured: operator = full access, viewer =
  read-only (`403` on mutations), SSE accepts `?api_key=`; per-client token
  bucket returns `429`. When no keys are set the API is open — that is a
  local-development convenience, **not** a production posture. Put it behind
  your gateway regardless.
- **Human-in-the-loop integrity.** Gate decisions require the step's
  single-use token bound to run+step and persisted server-side; forged or
  replayed tokens are rejected (`409`) and every decision is appended to a
  hash-stamped audit log.
- **Idempotent writes.** `POST /v1/runs` honours persisted `Idempotency-Key`s,
  so retried creates cannot double-start or double-charge.
- **Containers.** Non-root users, healthchecks, pinned base images,
  read-only root filesystem with tmpfs where writable paths are required,
  and `cap_drop: ALL`.
- **Supply chain.** Dependabot (pip/npm/actions/docker), `pip-audit` and
  `npm audit` reports as CI artifacts, CodeQL analysis, and an SBOM
  (syft) generated in CI. Known, tracked advisories live in
  [`docs/EVIDENCE.md`](docs/EVIDENCE.md).

## Out of scope

- Demo Mode simulated traces (synthetic by design; no real provider calls).
- Deployments without API keys enabled on a trusted network — document,
  don't report, unless it also bypasses an enabled control.
