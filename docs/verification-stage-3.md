# Stage 3 Verification

Verified on 2026-11-30 in `/Users/mmmz/Documents/Codex/HoldLedger`.

## Automated checks

| Check | Result |
|---|---|
| Ruff lint and formatting | Passed |
| Pytest including PostgreSQL integration | 26 passed |
| TypeScript `tsc --noEmit` | Passed |
| Vite production build | Passed |
| Alembic `0003` migration | Applied successfully |
| Docker Compose build and startup | Passed |

## Concurrency result

The real PostgreSQL integration test created one ticket inventory with capacity `12`.
It submitted `24` simultaneous order creations with separate idempotency keys.

```text
successful orders: 12
inventory conflicts: 12
reserved_qty: 12
sold_qty: 0
oversold: false
```

The same test also submitted two concurrent orders with one shared `Idempotency-Key`:

```text
returned order IDs: identical
replayed results: false + true
reserved quantity: 1
```

## API flow

The running Dockerized API was exercised with real credentials:

- Catalog returned one venue, one event, one session and two ticket types.
- First order creation returned `201`.
- Replaying the same key returned `201` with the same order ID and
  `Idempotency-Replayed: true`.
- Inventory availability decreased by one during the hold.
- Cancelling the order changed status to `CANCELLED`.
- Inventory reserved quantity returned to zero and availability was fully restored.

## Browser flow

Playwright used installed Google Chrome because the in-app Computer Use helper was unavailable.

- Desktop viewport: `1440 x 1000`.
- Mobile viewport: `390 x 844`.
- Login, catalog, inventory, order creation, idempotent replay, cancellation and mobile
  navigation were exercised.
- The catalog displayed one session and two ticket types.
- The inventory page displayed two inventory rows.
- Replaying the order key did not add a second order row.
- Cancelling the order displayed the cancelled state and released the reservation.
- The only console error was the expected anonymous `/auth/refresh` `401` before login.

## Stage boundary

Payment callbacks, payment state transitions, automatic 15-minute release, refund processing,
Transactional Outbox consumers and formal high-load reporting remain in later stages.

