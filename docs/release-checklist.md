# Release Checklist

## Source and configuration

- [ ] No `.env`, token, password, database volume or generated result is staged.
- [ ] `.env.example` contains placeholders, not production credentials.
- [ ] `pyproject.toml`, package version and API version are aligned.
- [ ] `uv.lock` and `frontend/pnpm-lock.yaml` are frozen.
- [ ] Migrations are append-only and `alembic upgrade head` succeeds from an empty database.

## Quality gates

- [ ] `uv run ruff check .`
- [ ] `uv run ruff format --check .`
- [ ] `uv run pytest -m "not integration"`
- [ ] PostgreSQL, Redis and RabbitMQ integration tests pass.
- [ ] Frontend typecheck and production build pass.
- [ ] Compose configuration validates.
- [ ] Manual full-stack workflow passes.
- [ ] 100-VU k6 contention test reports zero oversell.

## Security

- [ ] JWT and webhook secrets are replaced outside local development.
- [ ] Grafana/RabbitMQ default passwords are replaced.
- [ ] `/metrics` and management endpoints are restricted at the ingress.
- [ ] HTTPS and `HOLDLEDGER_SECURE_COOKIES=true` are enabled in deployment.
- [ ] Database application role remains `NOSUPERUSER NOBYPASSRLS`.
- [ ] Payment simulator is disabled outside local/demo environments.

## Operations

- [ ] PostgreSQL backup and restore are tested.
- [ ] Outbox backlog and dead-letter alerts have an owner.
- [ ] Queue depth, consumer lag, API errors and latency dashboards are reviewed.
- [ ] Retention policy exists for Outbox, processed messages and audit records.
- [ ] Rollback target and migration procedure are documented.

## Release

- [ ] CI is green on the release commit.
- [ ] Full-stack acceptance workflow is green.
- [ ] Version `1.0.0` is tagged after reviewing the diff.
- [ ] Release notes summarize transaction, reliability and observability guarantees.

This project is a technical implementation and has not been production-hardened for real payments
or regulatory ticketing requirements.
