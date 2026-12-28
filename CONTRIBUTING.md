# Contributing

```
 __        ___            ____                    _
 \ \      / / |__   ___  / ___| _ __   __ _  ___| | _____
  \ \ /\ / /| '_ \ / _ \ \___ \| '_ \ / _` |/ __| |/ / _ \
   \ V  V / | |_) |  __/  ___) | |_) | (_| | (__|   <  __/
    \_/\_/  |_.__/ \___| |____/| .__/ \__,_|\___|_|\_\___|
                               |_|
```

Origin: built for **Lightspeed India Warpspeed '25**; v2 refactored to
control-plane-grade (see `docs/AUDIT.md` → `docs/adr/` → `docs/EVIDENCE.md`).

## Setup (zero keys — Demo Mode needs nothing)
```bash
cp .env.example .env
make dev            # backend :8000 + frontend :5173
# or: docker compose up --build
```

## Before you push (the same gates CI runs)
```bash
make lint           # ruff + mypy strict + tsc + eslint + prettier
make test           # pytest --cov-fail-under=90 + vitest
make bench          # regenerate benchmark chart + results JSON
make shots          # regenerate screenshots (frontend must be running)
make openapi types  # if you touched the API contract
pre-commit install  # optional but recommended
```

## Rules
- Every number in the README must be reproducible by a command in this repo.
- Every chart/screenshot is generated — never hand-edit a PNG.
- API changes: regenerate `docs/openapi.json` + `frontend/src/api-types.ts`.
- No API keys, no personal data, ever (CI: gitleaks full-history scan).
- New consequential decisions → an ADR in `docs/adr/`.
