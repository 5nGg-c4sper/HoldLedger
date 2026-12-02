# Transactional Outbox and Reliable Consumers

## Guarantee

HoldLedger does not rely on a database commit and a RabbitMQ publish succeeding together.
Business state and an `outbox_events` row are committed in the same PostgreSQL transaction.
An independent relay publishes committed events afterwards. This provides:

- no committed order, refund or inventory state without a recoverable event;
- no published event for a transaction that later rolls back;
- at-least-once delivery instead of an unsafe claim of exactly-once transport;
- idempotent consumer outcomes backed by PostgreSQL uniqueness constraints.

PostgreSQL remains the source of truth for inventory and commercial state. RabbitMQ transports
work but is not queried to reconstruct the ledger.

## Write path

```mermaid
sequenceDiagram
    participant API as FastAPI
    participant PG as PostgreSQL
    participant Relay as Outbox Relay
    participant MQ as RabbitMQ
    participant Worker as Celery Worker
    API->>PG: BEGIN
    API->>PG: Lock order / inventory and change domain state
    API->>PG: Insert audit and outbox_events
    API->>PG: COMMIT
    Relay->>PG: Claim PENDING rows with SKIP LOCKED
    Relay->>MQ: Publish with routing key and publisher confirm
    Relay->>PG: Mark PUBLISHED
    MQ->>Worker: Deliver at least once
    Worker->>PG: Apply result + processed_messages in one transaction
```

Order creation, payment, cancellation, timeout release and refund request each use a store
transaction that writes the corresponding event:

| Domain transition | Outbox event |
|---|---|
| Order created | `ORDER_CREATED` |
| Payment accepted | `ORDER_PAID` |
| Order cancelled or expired | `ORDER_CANCELLED` |
| Refund accepted | `REFUND_REQUESTED` |
| Refund completed | `REFUND_COMPLETED` |

## Relay

The relay is a separate Compose process. For each tenant it:

1. sets the PostgreSQL tenant context;
2. selects due `PENDING` or `FAILED` events with `FOR UPDATE SKIP LOCKED`;
3. changes them to `PROCESSING`, increments attempts, and records a worker ID and lease;
4. publishes through Celery with publisher confirms;
5. marks `PUBLISHED`, or returns to `FAILED` with exponential `available_at` backoff.

An event left in `PROCESSING` beyond the lease interval becomes claimable again. This handles a
relay crash between database commit and broker acknowledgement. A duplicate publish is valid;
the consumer deduplicates the effect.

## Consumers and idempotency

Consumers use a database uniqueness boundary:

```text
UNIQUE (tenant_id, consumer_name, message_id)
```

The result row and `processed_messages` row commit together. Re-delivery returns `DUPLICATE`
without creating another notification or advancing the order again.

If the source Outbox row no longer exists, the message is `IGNORED` as a stale delivery. This
handles retention cleanup safely. When the source event still exists but its referenced aggregate
is missing, the integrity check fails and follows retry/DLQ rather than hiding corruption.

Notification consumer:

- projects order lifecycle events into local delivery records;
- never contacts a real email provider in this local project;
- uses the event ID as the de-duplication key.

Refund consumer:

- locks the refund and its order;
- accepts only `REFUNDING → REFUNDED`;
- records a simulated provider refund ID;
- writes `REFUND_COMPLETED`, audit and processed-message rows atomically.

## Retry and dead letter policy

Each Celery consumer retries at most three times with `1s`, `2s`, and `4s` countdowns. An
exhausted task rejects the AMQP delivery without requeue. Queue arguments route it to
`holdledger.dead` through `holdledger.dlx`.

Local failure exercise:

```bash
curl -X POST http://localhost:8000/api/v1/dev/outbox/fail-test \
  -H "Authorization: Bearer <tenant-admin-access-token>"
docker compose exec rabbitmq rabbitmqctl list_queues name messages_ready
```

The latest verification observed one ready message in `holdledger.dead`.

## State safety

The order state machine remains:

```text
PENDING_PAYMENT -> PAID | CANCELLED
PAID -> REFUNDING
REFUNDING -> REFUNDED
```

Outbox delivery does not grant permission to bypass the state machine. A duplicate or delayed
message can replay only the allowed transition. An illegal state raises and follows retry/DLQ
instead of silently mutating the order.

## Operational trade-offs

| Decision | Benefit | Cost |
|---|---|---|
| PostgreSQL Outbox | Atomic business state and intent | Relay latency and extra table growth |
| At-least-once | Survives crashes and reconnects | Consumers must enforce idempotency |
| `SKIP LOCKED` relay | Multiple relays can run safely | Event order is per aggregate, not global |
| Local processed-message table | Strong transactional de-duplication | One cleanup/retention policy is still needed |
| Direct exchange and routing keys | Simple observable topology | New event types require route configuration |

## Version 1 limits

- Refunds are full, single refunds per order.
- The refund provider is a simulator; no card or bank data is accepted.
- Refunding a sold ticket does not return inventory in v1.
- Notification delivery is persisted locally rather than sent externally.
- Outbox and processed-message retention jobs are not implemented yet.
- Stage 5 provides logs and records; stage 6 adds Prometheus metrics, dashboards and alerts.
