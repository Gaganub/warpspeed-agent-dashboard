.PHONY: dev dev-backend dev-frontend test lint bench shots badge compose-up compose-down openapi types clean hexgate assets

dev: ## both servers (backend :8000, frontend :5173)
	@trap 'kill 0' EXIT INT TERM; \
	python3 -m uvicorn backend.main:app --port 8000 & \
	cd frontend && npm run dev

dev-backend:
	python3 -m uvicorn backend.main:app --port 8000 --reload

dev-frontend:
	cd frontend && npm run dev

test: ## pytest (coverage >=90% gate) + vitest
	python3 -m pytest backend/tests -q --cov=backend --cov-fail-under=90
	cd frontend && npm run test

lint: ## ruff + mypy strict + tsc + eslint + prettier + hex-gate
	ruff check backend scripts
	mypy backend
	cd frontend && npm run typecheck && npm run lint && npm run format:check
	$(MAKE) hexgate

hexgate: ## fail on raw hex colors in frontend/src (design tokens only, ADR-0011)
	@if grep -rnE '#[0-9a-fA-F]{6}' frontend/src --include='*.ts' --include='*.tsx' | grep -vE '\.test\.(ts|tsx):|test/setup\.ts' | grep . ; then \
		echo "raw hex in frontend/src — use frontend/src/design/tokens.css"; exit 1; \
	else echo "hex-gate clean (design tokens only)"; fi

assets: ## redraw charts/SVGs from committed JSON+data (no re-benchmark, no servers)
	python3 scripts/make_banner.py
	python3 scripts/make_dag_svg.py
	python3 scripts/make_load_chart.py
	python3 scripts/make_cost_chart.py
	python3 scripts/benchmark_dag.py --from-json

bench: ## 30-trial benchmark -> chart + results JSON (committed artifacts)
	python3 scripts/benchmark_dag.py

shots: ## Playwright 1440x900 screenshots (needs frontend running on :5173)
	python3 scripts/capture_demo.py

badge: ## regenerate coverage badge from coverage.json
	python3 -m pytest backend/tests -q --cov=backend --cov-report=json:coverage.json
	python3 scripts/coverage_badge.py

openapi: ## export OpenAPI schema to docs/openapi.json
	python3 scripts/export_openapi.py

types: ## generate frontend/src/api-types.ts from docs/openapi.json
	python3 scripts/gen_frontend_types.py

compose-up: ## fresh-clone boot: cp .env.example .env first
	docker compose up --build

compose-down:
	docker compose down -v

clean:
	rm -rf frontend/dist frontend/coverage .coverage coverage.json backend/state.db*
