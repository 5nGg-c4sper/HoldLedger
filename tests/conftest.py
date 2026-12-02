import pytest
from fastapi.testclient import TestClient

from holdledger.api.app import create_app
from holdledger.config import Settings
from tests.helpers import StubHealthService


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        HOLDLEDGER_ENV="test",
        HOLDLEDGER_LOG_LEVEL="WARNING",
    )


@pytest.fixture
def client(settings: Settings) -> TestClient:
    app = create_app(settings, health_service=StubHealthService())
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def unhealthy_client(settings: Settings) -> TestClient:
    app = create_app(settings, health_service=StubHealthService(ready=False))
    with TestClient(app) as test_client:
        yield test_client
