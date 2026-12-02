from prometheus_client import Counter, Gauge, Histogram

HTTP_REQUESTS_TOTAL = Counter(
    "holdledger_http_requests_total",
    "HTTP requests handled by method, route template and response status.",
    ("method", "route", "status"),
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "holdledger_http_request_duration_seconds",
    "HTTP request latency by method and route template.",
    ("method", "route"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)

ORDER_OUTCOMES_TOTAL = Counter(
    "holdledger_order_outcomes_total",
    "Order creation outcomes from the HTTP use case.",
    ("outcome",),
)

INVENTORY_CONFLICTS_TOTAL = Counter(
    "holdledger_inventory_conflicts_total",
    "Order attempts rejected because inventory was insufficient.",
)

PAYMENT_CALLBACKS_TOTAL = Counter(
    "holdledger_payment_callbacks_total",
    "Processed payment callback outcomes.",
    ("status",),
)

ORDER_EXPIRY_RUNS_TOTAL = Counter(
    "holdledger_order_expiry_runs_total",
    "Expired-order scans by outcome.",
    ("outcome",),
)

ORDER_EXPIRED_TOTAL = Counter(
    "holdledger_orders_expired_total",
    "Orders cancelled and released by expiry scans.",
)

OUTBOX_PUBLISH_TOTAL = Counter(
    "holdledger_outbox_publish_total",
    "Outbox publish attempts by event type and outcome.",
    ("event_type", "outcome"),
)

OUTBOX_BACKLOG = Gauge(
    "holdledger_outbox_events",
    "Current Outbox event count by state.",
    ("status",),
)

OUTBOX_OLDEST_UNPUBLISHED_AGE_SECONDS = Gauge(
    "holdledger_outbox_oldest_unpublished_age_seconds",
    "Age of the oldest Outbox event that has not reached PUBLISHED.",
)

OUTBOX_RELAY_LAST_SUCCESS_TIMESTAMP_SECONDS = Gauge(
    "holdledger_outbox_relay_last_success_timestamp_seconds",
    "Unix timestamp of the last successful Outbox metrics refresh.",
)

CONSUMER_MESSAGES_TOTAL = Counter(
    "holdledger_consumer_messages_total",
    "Consumer task results.",
    ("consumer", "outcome"),
)

CONSUMER_FAILURES_TOTAL = Counter(
    "holdledger_consumer_failures_total",
    "Consumer failures by consumer, event type and retry disposition.",
    ("consumer", "event_type", "disposition"),
)

CONSUMER_PROCESSING_SECONDS = Histogram(
    "holdledger_consumer_processing_seconds",
    "Consumer task execution time.",
    ("consumer",),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
)


def record_http_request(
    *,
    method: str,
    route: str,
    status_code: int,
    duration_seconds: float,
) -> None:
    HTTP_REQUESTS_TOTAL.labels(
        method=method,
        route=route,
        status=str(status_code),
    ).inc()
    HTTP_REQUEST_DURATION_SECONDS.labels(method=method, route=route).observe(duration_seconds)


def record_order_outcome(outcome: str) -> None:
    ORDER_OUTCOMES_TOTAL.labels(outcome=outcome).inc()


def record_inventory_conflict() -> None:
    INVENTORY_CONFLICTS_TOTAL.inc()
