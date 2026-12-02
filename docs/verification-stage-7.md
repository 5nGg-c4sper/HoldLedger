# Stage 7 Verification

Verified on 2026-12-02 in `/Users/mmmz/Documents/Codex/HoldLedger`.

## Automated test matrix

| Suite | Result |
|---|---|
| Non-integration Pytest | 31 passed |
| PostgreSQL/Redis/RabbitMQ integration Pytest | 6 passed |
| Ruff and formatting | Passed |
| TypeScript `tsc --noEmit` | Passed |
| Vite production build | Passed |
| k6 script syntax and execution | Passed |

Integration coverage includes:

- PostgreSQL forced RLS with the non-superuser application role;
- 24 concurrent reservations against 12 units without oversell;
- duplicate and late signed payment callbacks;
- timeout cancellation and reservation release;
- refund idempotency and duplicate message processing;
- real Redis `SET NX`, TTL, `GET` and `DELETE`;
- real RabbitMQ exchange publish, temporary queue consume and ACK;
- Outbox-to-consumer event type assertions.

## 100-VU contention result

k6 image:

```text
grafana/k6:0.57.0
```

Scenario:

```text
VUs: 100
iterations: one per VU
limited capacity: 12
duration: 0.4 seconds active
```

Observed summary:

| Signal | Result |
|---|---|
| Orders created (`HTTP 201`) | 12 |
| Inventory conflicts (`HTTP 409`) | 88 |
| Unexpected responses | 0 |
| Check pass rate | 100% |
| HTTP request failure rate | 0% |
| HTTP P95 | 420 ms |
| `reserved_qty` | 12 |
| `sold_qty` | 0 |
| `available_qty` | 0 |

All k6 thresholds passed:

```text
checks rate == 1
http_req_failed rate == 0
http_req_duration P95 < 3s
```

## Direct PostgreSQL verification

The k6-created ticket was queried directly with SQL:

```text
capacity=12
reserved_qty=12
sold_qty=0
available_qty=0
version=12
```

Order rows:

```text
PENDING_PAYMENT=12
```

Inventory ledger:

```text
RESERVE movements=12
reserved units=12
```

No reservation exceeded capacity and no sold quantity was recorded before payment.

Prometheus independently observed:

```text
inventory_conflicts=88
order_outcomes{outcome="inventory_conflict"}=88
http_requests{status="409"}=88
```

This cross-checks the k6 client counters against server metrics and database state.

## Commands

```bash
uv run pytest -m "not integration"
HOLDLEDGER_TEST_DATABASE_URL='postgresql+psycopg://holdledger_app:change-me-app-local-only@127.0.0.1:5432/holdledger' \
HOLDLEDGER_TEST_REDIS_URL='redis://127.0.0.1:6379/0' \
HOLDLEDGER_TEST_RABBITMQ_URL='amqp://holdledger:change-me-local-only@127.0.0.1:5672/' \
uv run pytest -m integration
make loadtest
```

## Stage boundary

Stage 7 verifies correctness and a single-host local contention run. It does not include CI
pipeline automation, multi-host performance tuning, sustained soak duration, chaos injection or
capacity planning; those remain deployment hardening work in stage 8 or beyond.
