# Catalog, Inventory and Order Model

## Entity relationships

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ VENUES : owns
    VENUES ||--o{ EVENTS : hosts
    EVENTS ||--o{ EVENT_SESSIONS : schedules
    EVENT_SESSIONS ||--o{ TICKET_TYPES : sells
    TICKET_TYPES ||--|| INVENTORIES : protects
    ORDERS ||--o{ ORDER_ITEMS : contains
    TICKET_TYPES ||--o{ ORDER_ITEMS : snapshots
    ORDER_ITEMS ||--o{ INVENTORY_MOVEMENTS : records
    INVENTORIES ||--o{ INVENTORY_MOVEMENTS : ledger
    USERS ||--o{ ORDERS : places
    IDEMPOTENCY_RECORDS }o--|| ORDERS : replays
    ORDERS ||--o| REFUNDS : may_have
    ORDERS ||--o{ NOTIFICATIONS : produces
    TENANTS ||--o{ OUTBOX_EVENTS : owns
    TENANTS ||--o{ PROCESSED_MESSAGES : deduplicates
```

## Inventory accounting

Each `inventories` row owns:

```text
capacity
reserved_qty
sold_qty
version
```

The database enforces:

```text
reserved_qty >= 0
sold_qty >= 0
reserved_qty + sold_qty <= capacity
```

Order creation locks the inventory rows in ascending inventory ID order and increases
`reserved_qty`. Cancellation decreases the same quantity. Payment moves quantity from
`reserved_qty` to `sold_qty` in the same locked transaction.

## Order state machine

```mermaid
stateDiagram-v2
    [*] --> PENDING_PAYMENT
    PENDING_PAYMENT --> PAID
    PENDING_PAYMENT --> CANCELLED
    PAID --> REFUNDING
    REFUNDING --> REFUNDED
```

Signed callbacks use `PENDING_PAYMENT → PAID`; manual cancellation and Celery timeout scanning
use `PENDING_PAYMENT → CANCELLED`. A refund request uses `PAID → REFUNDING`, and the idempotent
refund consumer uses `REFUNDING → REFUNDED`.

## Payment callback flow

```mermaid
sequenceDiagram
    participant Provider
    participant API
    participant PG as PostgreSQL
    participant Worker as Celery Worker
    Provider->>API: Signed payment.succeeded event
    API->>API: HMAC and timestamp validation
    API->>PG: Lock order and check event ID
    PG->>PG: reserved_qty--, sold_qty++
    PG->>PG: PENDING_PAYMENT → PAID
    API-->>Provider: PROCESSED
    Provider->>API: Retry same event
    API-->>Provider: DUPLICATE
    Worker->>PG: Lock expired pending orders
    PG->>PG: Release reservation and mark CANCELLED
```

## Idempotent order creation

1. Acquire a transaction-level PostgreSQL advisory lock scoped by tenant, user and key.
2. Look up an existing completed idempotency record.
3. Reject a reused key if its request hash differs.
4. Otherwise lock inventory rows and create the order, items, movements and final response in
   one transaction.

A crash or business failure rolls back the record with the entire order transaction, so the same
key can be retried safely.

## Transactional Outbox

Domain mutations append an event in the same PostgreSQL transaction. The relay later claims due
rows with `SKIP LOCKED`, publishes through RabbitMQ and marks them `PUBLISHED`. Consumers record
their de-duplication key and result in one transaction.

```text
outbox_events
  status: PENDING | PROCESSING | PUBLISHED | FAILED
  attempts, available_at, locked_at, locked_by, last_error

processed_messages
  UNIQUE (tenant_id, consumer_name, message_id)
```

See [reliability.md](reliability.md) for transaction boundaries and failure handling.

