from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from holdledger.api.app import create_app
from holdledger.application.errors import ApplicationError
from holdledger.application.identity import (
    AuthResult,
    MembershipPage,
    OrganizationRecord,
    Principal,
)
from holdledger.config import Settings
from holdledger.domain.identity import ROLE_PERMISSIONS, MembershipRole
from tests.helpers import StubHealthService


class StaticIdentityService:
    def __init__(self, principal: Principal) -> None:
        self.principal = principal

    async def login(self, **kwargs) -> AuthResult:
        now = datetime.now(UTC)
        return AuthResult(
            access_token="login-access",
            refresh_token="login-refresh",
            access_expires_at=now + timedelta(minutes=15),
            refresh_expires_at=now + timedelta(days=7),
            principal=self.principal,
        )

    async def refresh(self, **kwargs) -> AuthResult:
        raise ApplicationError(
            "AUTH_INVALID_REFRESH",
            "Refresh token is invalid or expired",
            status_code=401,
        )

    async def authenticate_access(self, access_token: str) -> Principal:
        if access_token != "viewer-access":
            raise ApplicationError("AUTH_INVALID_TOKEN", "Invalid token", status_code=401)
        return self.principal

    async def list_organizations(self, principal: Principal) -> Sequence[OrganizationRecord]:
        return []

    async def create_organization(self, **kwargs):
        raise AssertionError("viewer must never reach the create handler")

    async def list_memberships(self, **kwargs):
        return MembershipPage(items=[], total=0)

    async def create_membership(self, **kwargs):
        raise AssertionError("viewer must never reach the create handler")

    async def list_audit_logs(self, **kwargs):
        raise AssertionError("viewer must never reach the audit handler")

    async def logout(self, **kwargs):
        return None


def viewer_principal(role: MembershipRole = MembershipRole.VIEWER) -> Principal:
    return Principal(
        user_id=uuid4(),
        email="viewer@example.com",
        display_name="Viewer",
        tenant_id=uuid4(),
        tenant_slug="demo",
        tenant_name="Demo",
        membership_id=uuid4(),
        organization_id=uuid4(),
        organization_name="HQ",
        role=role,
        membership_version=1,
        permissions=ROLE_PERMISSIONS[role],
    )


def test_bearer_authentication_and_rbac_denial() -> None:
    settings = Settings(_env_file=None, HOLDLEDGER_ENV="test")
    principal = viewer_principal()
    app = create_app(
        settings,
        health_service=StubHealthService(),
        identity_service=StaticIdentityService(principal),
    )

    with TestClient(app) as client:
        me = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer viewer-access"},
        )
        denied = client.post(
            "/api/v1/admin/organizations",
            json={"name": "Denied Org", "slug": "denied"},
            headers={"Authorization": "Bearer viewer-access"},
        )

    assert me.status_code == 200
    assert me.json()["role"] == "VIEWER"
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN"
    assert denied.json()["error"]["details"]["required_permission"] == "organization.manage"


def test_missing_refresh_cookie_clears_cookie_and_returns_unified_401() -> None:
    settings = Settings(_env_file=None, HOLDLEDGER_ENV="test")
    principal = viewer_principal()
    app = create_app(
        settings,
        health_service=StubHealthService(),
        identity_service=StaticIdentityService(principal),
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/auth/refresh")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_REFRESH_REQUIRED"
    assert "holdledger_refresh=" in response.headers["set-cookie"]


def test_login_sets_httponly_refresh_cookie_and_hides_it_from_json() -> None:
    settings = Settings(_env_file=None, HOLDLEDGER_ENV="test")
    principal = viewer_principal()
    app = create_app(
        settings,
        health_service=StubHealthService(),
        identity_service=StaticIdentityService(principal),
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_slug": "demo",
                "email": "viewer@example.com",
                "password": "Correct-Horse-123",
            },
        )

    assert response.status_code == 200
    assert response.json()["access_token"] == "login-access"
    assert "refresh_token" not in response.json()
    cookie = response.headers["set-cookie"]
    assert "holdledger_refresh=login-refresh" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
