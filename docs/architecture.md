# HoldLedger Architecture

## Delivery status

阶段 1 建立基础设施和分层边界；阶段 2 加入身份、成员和租户隔离；阶段 3–5 依次加入
库存交易、支付幂等和可靠消息闭环；阶段 6 补齐指标、告警与 Trace 关联；阶段 7 完成真实
依赖集成测试与 100 VU 防超卖压测；阶段 8 完成文档、CI、演示和发布验收。

| Stage | Status | Scope |
|---|---|---|
| 1 | Implemented | Foundation, health, observability context, local stack, admin shell |
| 2 | Implemented | Authentication, refresh tokens, RBAC, tenant isolation, audit |
| 3 | Implemented | Catalog, inventory reservation, idempotent order creation |
| 4 | Implemented | Payment callback idempotency and timeout release |
| 5 | Implemented | Transactional outbox, consumers, retry, DLQ and refunds |
| 6 | Implemented | Prometheus, Grafana, reliability alerts and trace-linked logs |
| 7 | Implemented | Full test matrix and real 100-VU concurrency load test |
| 8 | Implemented | Complete docs, CI, demo automation and release verification |

## Layer dependency rule

```mermaid
flowchart LR
    API[API: FastAPI] --> APP[Application: use cases]
    APP --> DOMAIN[Domain: entities and policies]
    INFRA[Infrastructure: SQLAlchemy, Redis, RabbitMQ] --> APP
    INFRA --> DOMAIN
    API --> INFRA
```

`domain` has no framework imports. `application` defines transaction and adapter ports.
`infrastructure` implements those ports. `api` translates HTTP into application commands.

## Runtime topology

```mermaid
flowchart TB
    Browser[React admin] --> Nginx[Nginx]
    Nginx --> API[FastAPI]
    API --> PG[(PostgreSQL 16)]
    API --> Redis[(Redis)]
    API --> Rabbit[(RabbitMQ)]
    Relay[Outbox relay] --> PG
    Relay --> Rabbit
    Worker[Celery worker] --> Rabbit
    Worker --> PG
    Beat[Celery beat] --> Rabbit
    API --> Prometheus
    Worker --> Prometheus
    Relay --> Prometheus
    Prometheus --> Grafana
```

## Reliability principles

1. PostgreSQL remains the source of truth for inventory and commercial state.
2. Redis is limited to cache, rate limiting and short-lived auxiliary data.
3. Order creation, inventory reservation, audit records and outbox events share one
   PostgreSQL transaction.
4. RabbitMQ provides at-least-once delivery. Consumers must be idempotent.
5. API errors have a stable envelope containing request and trace identifiers.
6. Health readiness checks actual dependency handshakes rather than returning constants.

## Stage 5 reliability model

The API and Celery workers never use RabbitMQ as the inventory ledger. Business state, audit and
Outbox intent commit atomically in PostgreSQL. A separate relay publishes with `SKIP LOCKED` and
a processing lease. Consumers enforce de-duplication in PostgreSQL and reject exhausted retries
to the `holdledger.dead` queue.

## Stage 1 boundaries

- The database migration creates only the `app` schema and tenant-context helper.
- No pretend catalog, stock, order or payment records are seeded.
- Celery has a dependency-free ping task to verify worker bootstrap.
- The admin shell fetches real API readiness and displays explicit unavailable states.

## Stage 2 identity model

```mermaid
erDiagram
    TENANTS ||--o{ ORGANIZATIONS : owns
    TENANTS ||--o{ MEMBERSHIPS : grants
    USERS ||--o{ MEMBERSHIPS : receives
    ORGANIZATIONS o|--o{ MEMBERSHIPS : scopes
    MEMBERSHIPS ||--o{ REFRESH_SESSIONS : opens
    TENANTS ||--o{ AUDIT_LOGS : records
```

- `users` is a global login identity.
- `memberships` is the tenant-specific role and organization assignment.
- `refresh_sessions` stores only SHA-256 token hashes and token-family lineage.
- Every tenant-owned identity table is protected by forced PostgreSQL RLS.
- Audit rows are append-only through a database trigger.

## Stage 3 transaction model

The catalog, inventory and order relationships are documented in
[domain-model.md](domain-model.md). PostgreSQL is the sole inventory authority. Redis does not
participate in reservation decisions.

Order creation uses a transaction-level advisory lock for Idempotency-Key serialization and
`SELECT ... FOR UPDATE` for inventory rows. Database check constraints remain the final defense
against negative or oversold inventory.


