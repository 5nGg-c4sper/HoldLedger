from fastapi.testclient import TestClient


def test_request_id_is_preserved_and_returned(client: TestClient) -> None:
    response = client.get("/health/live", headers={"X-Request-ID": "loadtest-request-42"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "loadtest-request-42"


def test_invalid_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/health/live", headers={"X-Request-ID": "contains spaces"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] != "contains spaces"


def test_traceparent_trace_id_is_propagated(client: TestClient) -> None:
    trace_id = "4bf92f3577b34da6a3ce929d0e0e4736"
    traceparent = f"00-{trace_id}-00f067aa0ba902b7-01"

    response = client.get("/health/live", headers={"traceparent": traceparent})

    assert response.status_code == 200
    assert response.headers["X-Trace-ID"] == trace_id


def test_not_found_uses_unified_error_envelope(client: TestClient) -> None:
    response = client.get("/does-not-exist", headers={"X-Request-ID": "missing-route-1"})

    assert response.status_code == 404
    payload = response.json()
    assert payload["error"]["code"] == "NOT_FOUND"
    assert payload["request_id"] == "missing-route-1"
    assert payload["trace_id"]
