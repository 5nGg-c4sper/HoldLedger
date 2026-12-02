# Changelog

## 1.0.0 - 2026-12-02

Initial stable release.

### Added

- Multi-tenant FastAPI backend with Pydantic v2 and SQLAlchemy 2.
- PostgreSQL forced row-level security and non-superuser application role.
- JWT access tokens, rotating HttpOnly refresh cookies, RBAC and audit logging.
- Venue, event, session, ticket type and PostgreSQL inventory ledger.
- Idempotent order creation with advisory locks and `SELECT FOR UPDATE`.
- Signed mock-payment callbacks, duplicate-event handling and timeout release.
- Celery Beat order expiry and prefork workers.
- Transactional Outbox with `SKIP LOCKED`, publisher confirms and lease recovery.
- RabbitMQ notification/refund queues, at-least-once delivery, retries and dead letters.
- Idempotent refund and notification consumers.
- Prometheus metrics, Grafana dashboard, reliability alerts and trace-linked JSON logs.
- React/Vite operations console covering the complete transaction lifecycle.
- Real PostgreSQL, Redis and RabbitMQ integration tests.
- k6 100-VU contention test with 12-unit inventory and zero-oversell verification.
- Docker Compose local stack, migrations, seed data, one-command demo and release docs.
- GitHub Actions CI and manual full-stack contention acceptance workflow.

### Safety boundaries

- No real payment provider, card or bank information is used.
- Refunds are full, single refunds per order and do not return sold inventory.
- Production hardening, external log/trace storage and Alertmanager paging remain deployment
  concerns.
