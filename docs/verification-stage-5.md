# Stage 5 Verification

Verified on 2026-12-01 in `/Users/mmmz/Documents/Codex/HoldLedger`.

## Automated checks

| Check | Result |
|---|---|
| Ruff and formatting | Passed |
| Non-integration Pytest suite | 29 passed |
| PostgreSQL integration suite | 4 passed |
| TypeScript `tsc --noEmit` | Passed |
| Vite production build | Passed |
| Alembic `0005_reliability` migration | Applied successfully |
| Docker Compose startup | API, PostgreSQL, Redis, RabbitMQ, worker, beat, relay and frontend healthy/running |

The integration suite covers:

- order creation Outbox rows and consumer idempotency;
- refund request idempotency and `PAID → REFUNDING → REFUNDED`;
- duplicate notification delivery creating only one notification;
- duplicate refund delivery advancing the order once;
- concurrent stock reservation without oversell;
- duplicate and late payment callbacks;
- timeout cancellation and stock release;
- PostgreSQL forced tenant row-level security.

## Real transaction verification

A real local API flow created an order, accepted a signed simulated payment, requested a refund
and waited for asynchronous consumption.

Observed result:

| Check | Observed |
|---|---|
| Order | `REFUNDED` |
| Refund | `SUCCEEDED` |
| Simulated provider refund ID | Present |
| `ORDER_CREATED`, `ORDER_PAID`, `REFUND_REQUESTED`, `REFUND_COMPLETED` | All `PUBLISHED` |
| Outbox attempts | `1` for each event |
| Notifications | `ORDER_CREATED`, `ORDER_PAID`, `REFUND_COMPLETED`, all `SENT` |

This was real state created through the running API and consumed by the running Celery worker;
no synthetic queue count or mocked business result was used for this check.

## Retry and DLQ verification

The local `TEST_ALWAYS_FAIL` event was published by the real Outbox relay.

Worker log sequence:

```text
retry: Retry in 1s
retry: Retry in 2s
retry: Retry in 4s
consumer_retries_exhausted
```

RabbitMQ then reported:

```text
holdledger.dead    messages_ready=1    messages_unacknowledged=0
```

The first DLQ run exposed an incorrect Task-instance logger access during retry exhaustion. The
implementation now uses the module logger. A unit regression test verifies that exhaustion raises
`Reject(requeue=False)`, and the repeated live test confirmed the message reached `holdledger.dead`.

## Browser verification

Playwright used installed Google Chrome at `1440 × 1000` and `390 × 844`.

The tested flow was:

```text
login -> create order -> simulate payment -> request refund
-> notification/outbox page -> refresh -> completed refund
```

Observed:

- page title `HoldLedger · Operations`;
- newly created order displayed;
- payment callback displayed `PROCESSED`;
- refund request was registered;
- notification page displayed real Outbox, notification and refund records;
- latest refund displayed `已完成`;
- mobile document width had no page-level horizontal overflow;
- Outbox used an internal scroll region and mobile rows kept status visible.

The only console error was the expected anonymous `/api/v1/auth/refresh` `401` before login.

## Stage boundary

Stage 5 does not add Prometheus metrics, dashboards, alert rules, the complete load-test suite or
final CI. Those remain stages 6–8. No real payment, bank account or card data is used.
