SHELL := /bin/bash
.DEFAULT_GOAL := help
API := cd api &&
WEB := cd web &&

.PHONY: help up down logs ps config migrate psql lint format typecheck test test-api test-web e2e scan \
        images tf-fmt tf-validate tf-scan seed-demo pin-actions hooks

help: ## List targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "%-14s %s\n", $$1, $$2}'

up: ## Start the local stack and wait until healthy
	docker compose up -d --build --wait
down: ## Stop the local stack (keeps volumes)
	docker compose down
logs: ## Follow logs
	docker compose logs -f --tail=100
ps: ## Show service health
	docker compose ps
config: ## Validate docker-compose.yml
	docker compose config -q
migrate: ## Run Alembic migrations in the local stack
	docker compose run --rm migrate
psql: ## Open psql as app_owner on the local database
	docker compose exec postgres psql -U app_owner -d insureit

lint: ## ruff, eslint, prettier, terraform fmt
	$(API) uv run ruff check . && uv run ruff format --check .
	$(WEB) npm run lint && npm run format:check
	$(MAKE) tf-fmt
format: ## Auto-format Python and TypeScript
	$(API) uv run ruff check --fix . && uv run ruff format .
	$(WEB) npm run format
typecheck: ## mypy --strict and tsc
	$(API) uv run mypy --strict app
	$(WEB) npm run typecheck
test-api: ## API and RLS tests (needs a local PostgreSQL: api/scripts/dev_db.sh or the compose postgres)
	$(API) uv run pytest -q
test-web: ## Front-end unit tests
	$(WEB) npm test
test: test-api test-web ## All unit tests
e2e: ## Playwright (requires `make up`)
	cd tests/e2e && npx playwright test
scan: ## bandit, pip-audit, npm audit, gitleaks
	$(API) uv run bandit -q -r app -c pyproject.toml && uv run pip-audit
	$(WEB) npm audit --audit-level=high
	gitleaks detect --redact --no-banner

images: ## Build the three images locally
	docker build -f api/Dockerfile --target api -t insureit-api:local .
	docker build -f api/Dockerfile --target worker -t insureit-worker:local .
	docker build -f web/Dockerfile --target runtime -t insureit-web:local .

tf-fmt: ## terraform fmt check
	terraform fmt -check -recursive infra
tf-validate: ## terraform validate (no backend, no credentials needed)
	cd infra && terraform init -backend=false -input=false && terraform validate
	cd infra/bootstrap && terraform init -backend=false -input=false && terraform validate
tf-scan: ## checkov on Terraform
	checkov -d infra --framework terraform --quiet --compact

seed-demo: ## Demo data in the LOCAL stack only: group DEMO, companies DEMOA/DEMOB, users, plants, policies
	docker compose run --rm -e INSUREIT_ENV=local api python -m app.seed demo

pin-actions: ## Print full commit SHAs for every `uses:` tag in workflows (needs git network access)
	@infra/scripts/pin_actions.sh

hooks: ## Install pre-commit hooks
	pre-commit install --install-hooks --hook-type pre-commit --hook-type commit-msg --hook-type pre-push
