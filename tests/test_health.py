from fastapi.testclient import TestClient


def test_liveness_is_independent_of_dependencies(client: TestClient) -> None:
    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["version"] == "1.0.0"


def test_readiness_reports_real_check_shape(client: TestClient) -> None:
    response = client.get("/health/ready")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    assert set(payload["checks"]) == {"postgres", "redis", "rabbitmq"}


def test_readiness_returns_503_when_a_dependency_is_down(unhealthy_client: TestClient) -> None:
    response = unhealthy_client.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"


def test_openapi_contains_only_versioned_business_routes(client: TestClient) -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/api/v1/system/info" in paths
    assert "/api/v1/auth/login" in paths
    assert "/api/v1/admin/memberships" in paths
    assert "/health/live" in paths
    assert "/system/info" not in paths
