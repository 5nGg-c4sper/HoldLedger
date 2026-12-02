from fastapi.testclient import TestClient

from holdledger.infrastructure.logging import (
    bind_log_context,
    request_id_context,
    trace_id_context,
)


def test_metrics_endpoint_exposes_operational_contract(client: TestClient) -> None:
    client.get("/health/live", headers={"traceparent": "00-" + "a" * 32 + "-" + "b" * 16 + "-01"})
    client.get("/api/v1/system/info")

    response = client.get("/metrics", follow_redirects=False)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    body = response.text
    assert "holdledger_http_requests_total" in body
    assert 'route="/health/live"' in body
    assert 'route="/api/v1/system/info"' in body
    assert "holdledger_order_outcomes_total" in body
    assert "holdledger_inventory_conflicts_total" in body
    assert "holdledger_outbox_events" in body
    assert "holdledger_consumer_failures_total" in body


def test_log_context_binding_restores_previous_values() -> None:
    assert request_id_context.get() is None
    assert trace_id_context.get() is None

    with bind_log_context(request_id="request-123", trace_id="c" * 32):
        assert request_id_context.get() == "request-123"
        assert trace_id_context.get() == "c" * 32

    assert request_id_context.get() is None
    assert trace_id_context.get() is None
