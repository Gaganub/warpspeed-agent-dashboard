## What & why

<!-- The change, and the problem or audit gap (docs/AUDIT.md Mx) it addresses. -->

## Verification

<!-- Paste the actual commands you ran and their key output. Claims without
     evidence do not merge: every README number must be reproducible. -->

- [ ] `make lint` clean (ruff · mypy strict · tsc · eslint · prettier · hex-gate)
- [ ] `make test` green (pytest coverage ≥90% + Vitest)
- [ ] Playwright e2e + axe run where UI changed
- [ ] Visuals regenerated with their committed scripts (never hand-edited PNGs)
- [ ] API contract regenerated if touched (`make openapi types`) — no drift
- [ ] ADR added/updated in `docs/adr/` for consequential decisions
- [ ] No secrets, API keys, or personal data anywhere in the diff

## Risks / follow-ups

<!-- Anything deliberately deferred, and where it is tracked. -->
