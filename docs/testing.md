# Test and Load-Test Strategy

## Test layers

| Layer | Purpose | Location |
|---|---|---|
| Unit/domain | State machines, hashes, auth primitives, API contracts | `tests/test_*.py` |
| Application ports | Service behavior with controlled stores | `tests/test_*.py` |
| PostgreSQL integration | RLS, inventory locks, callbacks, timeout and Outbox | `tests/integration/` |
| Redis integration | Real SET NX, TTL, GET and DELETE | `test_external_dependencies.py` |
| RabbitMQ integration | Real exchange publish, temporary queue consume and ACK | `test_external_dependencies.py` |
| Render/browser | Management flows, responsive layout and console health | Playwright |
| Contention load | Real 100-VU HTTP throughput against limited PostgreSQL inventory | `loadtest/contention.js` |

## Required behavior matrix

| Requirement | Automated coverage |
|---|---|
| Order state machine | Unit transition tests plus payment/refund integration |
| Duplicate payment callback | Signed callback integration test and event uniqueness |
| Insufficient inventory | HTTP 409 integration and k6 conflict counter |
| Timeout release | Celery-compatible expiry service integration |
| Concurrent no-oversell | 24 async concurrent order test |
| 100-user contention | k6 100 VUs against 12 tickets |
| Consumer idempotency | Duplicate notification/refund message integration |
| RLS isolation | Non-superuser PostgreSQL cross-tenant insertion test |
| Redis connectivity and TTL | Real Redis protocol test |
| RabbitMQ publish/consume | Real AMQP round trip test |
| Observability | `/metrics`, trace context and rule configuration tests |

## Local test commands

Fast suite:

```bash
uv run pytest -m "not integration"
```

Real dependency suite:

```bash
HOLDLEDGER_TEST_DATABASE_URL='postgresql+psycopg://holdledger_app:change-me-app-local-only@127.0.0.1:5432/holdledger' \
HOLDLEDGER_TEST_REDIS_URL='redis://127.0.0.1:6379/0' \
HOLDLEDGER_TEST_RABBITMQ_URL='amqp://holdledger:change-me-local-only@127.0.0.1:5672/' \
uv run pytest -m integration
```

The integration tests run against the Compose dependencies. The PostgreSQL tests use the
non-superuser application role so RLS remains active.

## k6 contention scenario

`loadtest/contention.js` uses one scenario:

```text
executor: per-vu-iterations
VUs: 100
iterations per VU: 1
limited inventory: 12
```

Setup creates a unique venue, published event, sales window and ticket type. Every virtual user
then sends one authenticated HTTP request with a unique Idempotency-Key.

Expected outcome:

```text
201 Created:              12
409 INVENTORY_INSUFFICIENT: 88
unexpected responses:       0
reserved_qty:              12
sold_qty:                   0
available_qty:              0
```

The threshold fails the run for any unexpected status, non-zero HTTP request failure rate or P95
latency above three seconds.

Run:

```bash
make loadtest
```

The script writes a machine-readable summary to `loadtest/results/k6-contention-summary.json`.
It also verifies catalog values during teardown. PostgreSQL is then queried directly to confirm
the number of order rows, reservation movements and the inventory row.

## Why this validates the database authority

All 100 requests reach the API rather than a Python-only fake concurrency loop. Each request enters
the real FastAPI dependency chain, acquires the PostgreSQL advisory idempotency lock, tries to lock
the inventory row with `FOR UPDATE`, and either inserts an order or returns inventory conflict.
The final capacity/reserved/sold row and reservation movement sum are checked in PostgreSQL.

Redis is not involved in this decision. It remains restricted to cache, rate limiting and
short-lived auxiliary state.

## Isolation and limitations

- Integration tests use uniquely suffixed records and clean up their PostgreSQL rows.
- k6 creates a uniquely named real event and leaves order evidence for direct SQL verification.
- Pending reservations expire through the ordinary timeout worker after the configured hold.
- The local k6 result validates one API instance and the local PostgreSQL/Compose topology.
- Multi-node API benchmarking, network fault injection and sustained soak testing are outside
  stage 7; CI automation is stage 8.
