from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from holdledger.application.errors import ApplicationError
from holdledger.application.identity import (
    AuthResult,
    IdentityService,
    LoginCandidate,
    MembershipPage,
    MembershipRecord,
    OrganizationRecord,
    Principal,
    RequestContext,
    RotationOutcome,
    RotationResult,
)
from holdledger.config import Settings
from holdledger.domain.identity import ROLE_PERMISSIONS, MembershipRole
from holdledger.infrastructure.security.passwords import PasswordHasher
from holdledger.infrastructure.security.tokens import TokenService

CLIENT = RequestContext(
    ip_address="127.0.0.1",
    user_agent="pytest",
    request_id="test-request",
    trace_id="0" * 32,
)


class FakeIdentityStore:
    def __init__(self, principal: Principal, candidate: LoginCandidate) -> None:
        self.principal = principal
        self.candidate = candidate
        self.rotation_outcome = RotationOutcome.ROTATED
        self.failures: list[dict] = []
        self.revoked = False
        self.created_sessions: list[dict] = []

    async def find_login_candidate(self, tenant_slug: str, email: str):
        if tenant_slug == self.candidate.tenant_slug and email == self.candidate.email:
            return self.candidate
        return None

    async def record_auth_event(self, **kwargs):
        self.failures.append(kwargs)

    async def create_refresh_session(self, **kwargs):
        self.created_sessions.append(kwargs)
        return self.principal if kwargs["candidate"].membership_version == 1 else None

    async def load_principal(self, **kwargs):
        return self.principal

    async def rotate_refresh_session(self, **kwargs):
        return RotationResult(self.rotation_outcome, self.principal)

    async def revoke_refresh_session(self, **kwargs):
        self.revoked = True
        return True

    async def list_organizations(self, tenant_id: UUID):
        return []

    async def create_organization(self, **kwargs):
        now = datetime.now(UTC)
        return OrganizationRecord(
            id=uuid4(),
            name=kwargs["name"],
            slug=kwargs["slug"],
            status="ACTIVE",
            created_at=now,
        )

    async def list_memberships(self, **kwargs):
        return MembershipPage(items=[], total=0)

    async def create_membership(self, **kwargs):
        now = datetime.now(UTC)
        return MembershipRecord(
            id=uuid4(),
            user_id=uuid4(),
            email=kwargs["email"],
            display_name=kwargs["display_name"],
            role=kwargs["role"],
            status="ACTIVE",
            organization_id=kwargs["organization_id"],
            organization_name=None,
            version=1,
            created_at=now,
        )

    async def list_audit_logs(self, **kwargs):
        raise NotImplementedError


def make_identity() -> tuple[
    IdentityService,
    FakeIdentityStore,
    LoginCandidate,
    Principal,
]:
    settings = Settings(_env_file=None, HOLDLEDGER_ENV="test")
    password_hasher = PasswordHasher(iterations=1_000)
    user_id, tenant_id, membership_id, organization_id = uuid4(), uuid4(), uuid4(), uuid4()
    role = MembershipRole.TENANT_ADMIN
    principal = Principal(
        user_id=user_id,
        email="admin@example.com",
        display_name="Admin",
        tenant_id=tenant_id,
        tenant_slug="demo",
        tenant_name="Demo",
        membership_id=membership_id,
        organization_id=organization_id,
        organization_name="HQ",
        role=role,
        membership_version=1,
        permissions=ROLE_PERMISSIONS[role],
    )
    candidate = LoginCandidate(
        tenant_id=tenant_id,
        tenant_slug="demo",
        tenant_name="Demo",
        user_id=user_id,
        email=principal.email,
        display_name=principal.display_name,
        password_hash=password_hasher.hash("Correct-Horse-123"),
        membership_id=membership_id,
        organization_id=organization_id,
        organization_name="HQ",
        role=role,
        membership_version=1,
    )
    store = FakeIdentityStore(principal, candidate)
    service = IdentityService(
        store=store,
        token_service=TokenService(settings),
        password_hasher=password_hasher,
        settings=settings,
    )
    return service, store, candidate, principal


@pytest.mark.asyncio
async def test_login_returns_rotating_tokens_and_principal() -> None:
    service, store, _, principal = make_identity()

    result = await service.login(
        tenant_slug="demo",
        email="admin@example.com",
        password="Correct-Horse-123",
        client=CLIENT,
    )

    assert result.principal == principal
    assert result.access_token != result.refresh_token
    assert store.created_sessions
    assert store.created_sessions[0]["token_hash"] != result.refresh_token


@pytest.mark.asyncio
async def test_wrong_password_records_audit_and_returns_generic_error() -> None:
    service, store, _, _ = make_identity()

    with pytest.raises(ApplicationError) as exc_info:
        await service.login(
            tenant_slug="demo",
            email="admin@example.com",
            password="definitely-wrong",
            client=CLIENT,
        )

    assert exc_info.value.code == "AUTH_INVALID_CREDENTIALS"
    assert store.failures[0]["details"]["reason"] == "INVALID_PASSWORD"


@pytest.mark.asyncio
async def test_refresh_uses_a_new_token() -> None:
    service, _, _, _ = make_identity()
    first: AuthResult = await service.login(
        tenant_slug="demo",
        email="admin@example.com",
        password="Correct-Horse-123",
        client=CLIENT,
    )

    second = await service.refresh(refresh_token=first.refresh_token, client=CLIENT)

    assert second.refresh_token != first.refresh_token
    assert second.access_token != first.access_token


@pytest.mark.asyncio
async def test_refresh_reuse_is_rejected_with_reason() -> None:
    service, store, _, _ = make_identity()
    first = await service.login(
        tenant_slug="demo",
        email="admin@example.com",
        password="Correct-Horse-123",
        client=CLIENT,
    )
    store.rotation_outcome = RotationOutcome.REUSE_DETECTED

    with pytest.raises(ApplicationError) as exc_info:
        await service.refresh(refresh_token=first.refresh_token, client=CLIENT)

    assert exc_info.value.code == "AUTH_REFRESH_REJECTED"
    assert exc_info.value.details == {"reason": "REUSE_DETECTED"}


@pytest.mark.asyncio
async def test_logout_revokes_matching_refresh_session() -> None:
    service, store, _, _ = make_identity()
    result = await service.login(
        tenant_slug="demo",
        email="admin@example.com",
        password="Correct-Horse-123",
        client=CLIENT,
    )

    await service.logout(refresh_token=result.refresh_token, client=CLIENT)

    assert store.revoked is True
