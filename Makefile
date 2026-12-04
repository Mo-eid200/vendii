.PHONY: up down logs migrate seed test test-sql test-sql-vanilla lint fmt web api psql reset

up:            ## start everything (first run builds images, migrates, seeds demo data)
	docker compose up -d --build
	@echo "API http://localhost:8000/docs · Web http://localhost:3000 · Mail http://localhost:8025 · MinIO http://localhost:9001"

down:
	docker compose down

reset:         ## wipe all local data
	docker compose down -v

logs:
	docker compose logs -f api worker web

migrate:
	docker compose run --rm migrate vendii migrate

seed:
	docker compose run --rm migrate sh -c "vendii catalog publish && vendii dev seed"

test:          ## backend unit tests + invariants against the real stack database
	docker compose run --rm migrate sh -c "pytest -q"
	$(MAKE) test-sql

test-sql:      ## database invariant tests on the docker Postgres (PostGIS + pgvector)
	docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U vendii -d vendii < backend/tests/sql/test_invariants.sql

test-sql-vanilla: ## same, on any plain Postgres 16 via a shim (no extensions needed)
	cd backend && ./tests/sql/run_vanilla.sh

lint:
	cd backend && ruff check src tests && mypy src
	cd frontend && npm run lint && npm run typecheck

fmt:
	cd backend && ruff format src tests && ruff check --fix src tests

psql:
	docker compose exec postgres psql -U vendii -d vendii
