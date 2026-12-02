# Observability and Reliability Signals

## Goals

HoldLedger exposes operational signals for the synchronous API and the asynchronous transaction
pipeline. Dashboards and alerts use real process metrics; the system does not synthesize traffic
or success values.

The four primary questions are:

1. Is the API serving requests successfully and how quickly?
2. Are orders succeeding, and how often does inventory become the limiting factor?
3. Is the Transactional Outbox draining without excessive backlog?
4. Are consumers succeeding, retrying or exhausting retries?

## Runtime topology

```mermaid
flowchart LR
    API[FastAPI :8000 /metrics] --> Prometheus
    Worker[Celery Worker :9101] --> Prometheus
    Relay[Outbox Relay :9102] --> Prometheus
    Prometheus[Prometheus :9090] --> Grafana[Grafana :3000]
```

Prometheus scrapes every five seconds. Grafana provisions its Prometheus datasource and the
`HoldLedger · Transaction Reliability` dashboard automatically.

Local URLs:

| Surface | URL |
|---|---|
| Management observability page | http://localhost:8080 |
| Prometheus | http://localhost:9090 |
| Prometheus alerts | http://localhost:9090/alerts |
| Grafana dashboard | http://localhost:3000/d/holdledger-overview |
| API metrics | http://localhost:8000/metrics |
| Worker metrics | http://localhost:9101/metrics |
| Relay metrics | http://localhost:9102/metrics |

## Metric catalog

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `holdledger_http_requests_total` | counter | method, route, status | HTTP volume by bounded route template |
| `holdledger_http_request_duration_seconds` | histogram | method, route | Request latency and P95 |
| `holdledger_order_outcomes_total` | counter | outcome | Created, idempotent replay, inventory conflict or rejection |
| `holdledger_inventory_conflicts_total` | counter | none | Atomic reservation rejections |
| `holdledger_payment_callbacks_total` | counter | status | Processed, duplicate or rejected callbacks |
| `holdledger_orders_expired_total` | counter | none | Orders released by expiry scanning |
| `holdledger_outbox_events` | gauge | status | Current Outbox state counts |
| `holdledger_outbox_oldest_unpublished_age_seconds` | gauge | none | Age of oldest non-published event |
| `holdledger_outbox_publish_total` | counter | event_type, outcome | Relay publish attempts |
| `holdledger_consumer_messages_total` | counter | consumer, outcome | Consumer result counts |
| `holdledger_consumer_failures_total` | counter | consumer, event_type, disposition | Retry and exhausted failures |
| `holdledger_consumer_processing_seconds` | histogram | consumer | Consumer execution latency |

Route labels use FastAPI route templates such as `/api/v1/orders/{order_id}/cancel`, not raw URL
paths. This prevents order IDs from creating unbounded series cardinality.

Order success rate is computed from counters:

```promql
100 * sum(rate(holdledger_order_outcomes_total{outcome=~"created|replayed"}[5m]))
/ clamp_min(sum(rate(holdledger_order_outcomes_total[5m])), 0.001)
```

## Celery multiprocess metrics

Celery uses a prefork pool. Each child process writes Prometheus multiprocess metric files under
`/tmp/holdledger-prometheus`. A dedicated worker wrapper starts an HTTP server with
`MultiProcessCollector`, so counters from both child processes are visible at port `9101`.

Without multiprocess collection, metrics written by Celery child processes would be invisible to
the parent HTTP server.

## Trace propagation

```mermaid
sequenceDiagram
    participant Client
    participant API
    participant PG as PostgreSQL
    participant Relay
    participant Worker
    Client->>API: traceparent
    API->>PG: audit + outbox(trace_id, request_id)
    Relay->>Relay: restore trace context
    Relay->>Worker: message(trace_id, request_id)
    Worker->>Worker: restore context for JSON logs
```

The API accepts a valid W3C `traceparent` or creates a new Trace ID. The ID is returned in
`X-Trace-ID`, stored with audit/Outbox data, included in task payloads, and restored in consumer
logging context. Structured JSON records include `service`, `environment`, `request_id` and
`trace_id`.

## Alert rules

| Alert | Condition | Severity |
|---|---|---|
| `HoldLedgerApiDown` | API target down for 1 minute | critical |
| `HoldLedgerOutboxRelayStale` | Relay metric older than 30 seconds | critical |
| `HoldLedgerHttp5xxRateHigh` | 5xx ratio above 5% for 5 minutes | warning |
| `HoldLedgerInventoryConflictsElevated` | more than 5 conflicts/s for 5 minutes | warning |
| `HoldLedgerOutboxBacklogHigh` | more than 50 unpublished events for 5 minutes | warning |
| `HoldLedgerOutboxOldestEventStale` | oldest unpublished event above 120 seconds | warning |
| `HoldLedgerConsumerFailures` | exhausted consumer failure in the last 5 minutes | critical |

Rules are loaded by Prometheus. This stage does not add Alertmanager paging or an external log /
trace backend.

## Security and cardinality

- Metric labels exclude tenant IDs, user IDs, order IDs and other high-cardinality dimensions.
- Logs contain identifiers but never JWTs, refresh cookies, payment signatures or passwords.
- `/metrics` is exposed for the local Compose network. Production deployments should restrict it
  at the ingress or internal observability network boundary.

## Stage limits

- Grafana credentials are local-development defaults and must be replaced outside local use.
- Prometheus data is persisted in a Docker volume, but no remote long-term storage is configured.
- Alert rules do not page an on-call system because Alertmanager is outside this stage.
- Logs remain structured JSON on stdout; centralized storage with Loki/ELK is not included.
