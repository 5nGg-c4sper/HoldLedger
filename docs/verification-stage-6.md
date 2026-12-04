# Stage 6 Verification

Verified on 2026-12-01 in `/Users/mmmz/Documents/Codex/HoldLedger`.

## Automated checks

| Check | Result |
|---|---|
| Non-integration Pytest | 31 passed |
| PostgreSQL integration suite | 4 passed |
| Ruff and formatting | Passed |
| TypeScript `tsc --noEmit` | Passed |
| Vite production build | Passed |
| Compose config validation | Passed |
| Prometheus and Grafana images | Pulled and started |

## Prometheus scrape targets

| Target | Health |
|---|---|
| `api:8000/metrics` | up |
| `worker:9101/metrics` | up |
| `outbox-relay:9102/metrics` | up |

All seven alert rules were loaded with rule health `ok`.
The Relay freshness rule remained inactive while the relay was healthy. The real exhausted
consumer event caused `HoldLedgerConsumerFailures` to enter `firing` with consumer
`notification`.

## Dashboard and browser verification

Playwright used installed Google Chrome with Browser plugin unavailable:

- management page at `1440 x 1000` and `390 x 844`;
- Grafana dashboard at `1440 x 1000`.

Checks:

| Check | Result |
|---|---|
| Management page identity and meaningful content | Passed |
| Five live metric cards | Passed |
| Five documented alert rules | Passed |
| Grafana login and dashboard route | Passed |
| Grafana datasource | `Prometheus` at `http://prometheus:9090` |
| Grafana dashboard panels | 9 loaded |
| Mobile page-level horizontal overflow | None |
| Browser framework overlay | None |
| Application console | Only expected anonymous refresh `401` before login |
| Grafana console | No errors or warnings |

The dashboard showed a real API request rate, 100% order success rate for the current traffic
window, 21.25 ms P95 latency, Outbox state history and consumer outcome/failure panels.

After the fault-alert proof was captured, the intentional dead-letter entries were removed. The
final queue snapshot is zero for default, notification, refund and dead queues, and Prometheus
reports no firing alerts.

## Real business traffic

A real API flow created an intentionally conflicting order, then created and paid a valid order.
A second flow requested a refund. A fault event exercised retry exhaustion.

Prometheus observed:

| Signal | Value |
|---|---|
| HTTP `201` responses | 2 |
| HTTP `409` responses | 1 |
| Order outcome `created` | 1 |
| Order outcome `inventory_conflict` | 1 |
| Inventory conflicts | 1 |
| Notification consumer `PROCESSED` | 3 |
| Refund consumer `PROCESSED` | 1 |
| Consumer retry failures | 3 |
| Consumer exhausted failures | 1 |

The integration run separately verifies 24 concurrent requests against 12 tickets: 12 orders are
created, 12 return inventory conflict, and the database never oversells.

## Trace verification

The fixed Trace ID `5fc92f3577b34da6a3ce929d0e0e4736` was supplied to the API.

It was observed in:

- the signed payment request audit/outbox path;
- the Outbox Relay `outbox_event_published` JSON record;
- Worker `consumer_message_completed` records for `ORDER_CREATED` and `ORDER_PAID`;
- Worker `consumer_retry_scheduled` and `consumer_retries_exhausted` records.

This proves the Trace ID survives the HTTP-to-PostgreSQL-to-RabbitMQ-to-Celery boundary.

## Implementation issues found and fixed

1. The API metrics endpoint initially redirected `/metrics` to `/metrics/`; it now returns `200`
   directly for same-origin frontend access.
2. The relay initially served an empty custom Prometheus registry; single-process metrics now use
   the default process registry.
3. The Relay stale alert initially matched zero-valued placeholders registered in API and Worker
   processes; it is now scoped to `job="holdledger-outbox-relay"`.

## Stage boundary

Stage 6 provides metrics, dashboards, alert rules and trace-linked structured logs. Formal k6 or
Formal contention load results, CI and final release documentation remain stages 7–8.
