# Stage 4 Verification

Verified on 2026-11-30 in `/Users/mmmz/Documents/Codex/HoldLedger`.

## Automated checks

| Check | Result |
|---|---|
| Ruff lint and formatting | Passed |
| Pytest including PostgreSQL integration | 31 passed |
| TypeScript `tsc --noEmit` | Passed |
| Vite production build | Passed |
| Alembic `0004` migration | Applied successfully |
| Docker Compose build and startup | Passed |

## Payment and timeout behavior

- HMAC signatures use the raw request body and Unix timestamp.
- Stale timestamps and modified signatures are rejected.
- A valid callback changes `PENDING_PAYMENT` to `PAID`.
- `reserved_qty` is decremented and `sold_qty` is incremented in one transaction.
- A `CONFIRM_SALE` inventory movement is written.
- Re-delivery of the same event returns `DUPLICATE` without changing inventory again.
- A signed callback after timeout cancellation is persisted as `REJECTED`; the order remains
  `CANCELLED`.
- The timeout task changed an expired order to `CANCELLED` and released its reservation.

## Celery verification

The worker registered:

```text
holdledger.orders.expire
holdledger.system.ping
```

Beat logs showed `holdledger.orders.expire` running every 30 seconds. Successful runs returned:

```text
{'expired_orders': 0}
```

The integration test separately inserted an already-expired order and verified that the same
release path changed it to `CANCELLED`.

## Browser flow

Playwright used installed Google Chrome:

- Created a new pending order.
- Opened the payment and callback page.
- Executed a signed simulator callback through the same processing service.
- Callback inspector displayed `PROCESSED` and order status `PAID`.
- Inventory displayed `reserved_qty = 0`, `sold_qty = 1`.
- Mobile payment layout was checked at `390 x 844`.
- The only browser console error was the expected anonymous `/auth/refresh` `401` before login.

## Stage boundary

This is a local simulator only. No card number, bank account or real payment provider is used.
Refund processing, Transactional Outbox, RabbitMQ consumers, tracing metrics and formal load
testing remain in later stages.

