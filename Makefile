.PHONY: help install up down logs monitor migrate db-roles seed demo test test-integration loadtest lint format build frontend-install frontend-build

help:
	@printf "HoldLedger development commands\n\n"
	@printf "  make install           Install backend and frontend dependencies\n"
	@printf "  make up                Build and start the local stack\n"
	@printf "  make down              Stop the local stack\n"
	@printf "  make logs              Follow application logs\n"
	@printf "  make monitor           Follow Prometheus, Grafana and worker logs\n"
	@printf "  make migrate           Apply database migrations locally\n"
	@printf "  make db-roles          Provision the non-superuser application role\n"
	@printf "  make seed              Create or verify the local demo tenant\n"
	@printf "  make demo              Run the real order-payment-refund demo\n"
	@printf "  make test              Run the backend test suite\n"
	@printf "  make test-integration  Run PostgreSQL, Redis and RabbitMQ tests\n"
	@printf "  make loadtest          Run 100-VU inventory contention with k6\n"
	@printf "  make lint              Run Ruff and TypeScript checks\n"
	@printf "  make format            Format Python code\n"
	@printf "  make build             Build API and frontend artifacts\n"

install:
	uv sync
	cd frontend && pnpm install --frozen-lockfile

up:
	docker compose up --build

down:
	docker compose down

logs:
	docker compose logs -f api worker frontend

monitor:
	docker compose logs -f worker outbox-relay prometheus grafana

migrate:
	uv run alembic upgrade head

db-roles:
	uv run python -m holdledger.bootstrap.database_roles

seed:
	uv run python -m holdledger.bootstrap.seed

demo:
	uv run python scripts/demo_flow.py

test:
	uv run pytest

test-integration:
	HOLDLEDGER_TEST_DATABASE_URL='postgresql+psycopg://holdledger_app:change-me-app-local-only@127.0.0.1:5432/holdledger' \
	HOLDLEDGER_TEST_REDIS_URL='redis://127.0.0.1:6379/0' \
	HOLDLEDGER_TEST_RABBITMQ_URL='amqp://holdledger:change-me-local-only@127.0.0.1:5672/' \
	uv run pytest -m integration

loadtest:
	mkdir -p loadtest/results
	docker run --rm --network holdledger_default --user "$$(id -u):$$(id -g)" \
		-v "$(CURDIR)/loadtest:/scripts" \
		-e BASE_URL=http://api:8000 grafana/k6:0.57.0 run /scripts/contention.js

lint:
	uv run ruff check .
	cd frontend && pnpm typecheck

format:
	uv run ruff format .
	uv run ruff check --fix .

build:
	uv build
	cd frontend && pnpm build

frontend-install:
	cd frontend && pnpm install --frozen-lockfile

frontend-build:
	cd frontend && pnpm build

