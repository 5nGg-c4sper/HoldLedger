import hashlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Protocol
from uuid import UUID, uuid4

from holdledger.application.errors import ApplicationError
from holdledger.config import Settings
from holdledger.domain.identity import (
    MembershipRole,
    Principal,
)
from holdledger.infrastructure.security.passwords import PasswordHasher
from holdledger.infrastructure.security.tokens import (
    AccessClaims,
    RefreshClaims,
    TokenService,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RequestContext:
    ip_address: str | None
    user_agent: str | None
    request_id: str | None
    trace_id: str | None


@dataclass(frozen=True, slots=True)
class LoginCandidate:
    tenant_id: UUID
    tenant_slug: str
    tenant_name: str
    user_id: UUID
    email: str
    display_name: str
    password_hash: str
    membership_id: UUID
    organization_id: UUID | None
    organization_name: str | None
    role: MembershipRole
    membership_version: int


@dataclass(frozen=True, slots=True)
class OrganizationRecord:
    id: UUID
    name: str
    slug: str
    status: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class MembershipRecord:
    id: UUID
    user_id: UUID
    email: str
    display_name: str
    role: MembershipRole
    status: str
    organization_id: UUID | None
    organization_name: str | None
    version: int
    created_at: datetime


@dataclass(frozen=True, slots=True)
class MembershipPage:
    items: Sequence[MembershipRecord]
    total: int


@dataclass(frozen=True, slots=True)
class AuditRecord:
    id: UUID
    actor_email: str | None
    action: str
    resource_type: str
    resource_id: UUID | None
    outcome: str
    request_id: str | None
    trace_id: str | None
    details: dict
    created_at: datetime


@dataclass(frozen=True, slots=True)
class AuditPage:
    items: Sequence[AuditRecord]
    total: int


class RotationOutcome(StrEnum):
    ROTATED = "ROTATED"
    INVALID = "INVALID"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"
    REUSE_DETECTED = "REUSE_DETECTED"


@dataclass(frozen=True, slots=True)
class RotationResult:
    outcome: RotationOutcome
    principal: Principal | None = None


@dataclass(frozen=True, slots=True)
class AuthResult:
    access_token: str
    refresh_token: str
    access_expires_at: datetime
    refresh_expires_at: datetime
    principal: Principal


class IdentityStore(Protocol):
    async def find_login_candidate(
        self,
        tenant_slug: str,
        email: str,
    ) -> LoginCandidate | None: ...

    async def record_auth_event(
        self,
        *,
        tenant_id: UUID,
        actor_user_id: UUID | None,
        action: str,
        outcome: str,
        client: RequestContext,
        details: dict,
    ) -> None: ...

    async def create_refresh_session(
        self,
        *,
        candidate: LoginCandidate,
        session_id: UUID,
        token_hash: str,
        expires_at: datetime,
        client: RequestContext,
    ) -> Principal | None: ...

    async def load_principal(
        self,
        *,
        tenant_id: UUID,
        user_id: UUID,
        session_id: UUID,
        membership_version: int,
    ) -> Principal | None: ...

    async def rotate_refresh_session(
        self,
        *,
        tenant_id: UUID,
        session_id: UUID,
        incoming_token_hash: str,
        new_session_id: UUID,
        new_token_hash: str,
        new_expires_at: datetime,
        membership_version: int,
        client: RequestContext,
    ) -> RotationResult: ...

    async def revoke_refresh_session(
        self,
        *,
        tenant_id: UUID,
        session_id: UUID,
        token_hash: str,
        client: RequestContext,
    ) -> bool: ...

    async def list_organizations(self, tenant_id: UUID) -> Sequence[OrganizationRecord]: ...

    async def create_organization(
        self,
        *,
        tenant_id: UUID,
        name: str,
        slug: str,
        actor_user_id: UUID,
        client: RequestContext,
    ) -> OrganizationRecord: ...

    async def list_memberships(
        self,
        *,
        tenant_id: UUID,
        limit: int,
        offset: int,
    ) -> MembershipPage: ...

    async def create_membership(
        self,
        *,
        tenant_id: UUID,
        organization_id: UUID | None,
        email: str,
        display_name: str,
        role: MembershipRole,
        initial_password_hash: str | None,
        actor_user_id: UUID,
        client: RequestContext,
    ) -> MembershipRecord: ...

    async def list_audit_logs(
        self,
        *,
        tenant_id: UUID,
        limit: int,
        offset: int,
    ) -> AuditPage: ...


class IdentityService:
    def __init__(
        self,
        *,
        store: IdentityStore,
        token_service: TokenService,
        password_hasher: PasswordHasher,
        settings: Settings,
    ) -> None:
        self._store = store
        self._tokens = token_service
        self._passwords = password_hasher
        self._settings = settings
        self._dummy_hash = password_hasher.hash("not-a-real-password")

    async def login(
        self,
        *,
        tenant_slug: str,
        email: str,
        password: str,
        client: RequestContext,
    ) -> AuthResult:
        normalized_email = email.strip().lower()
        candidate = await self._store.find_login_candidate(
            tenant_slug=tenant_slug.strip().lower(),
            email=normalized_email,
        )
        if candidate is None:
            self._passwords.verify(password, self._dummy_hash)
            raise _invalid_credentials()

        if not self._passwords.verify(password, candidate.password_hash):
            await self._store.record_auth_event(
                tenant_id=candidate.tenant_id,
                actor_user_id=candidate.user_id,
                action="AUTH_LOGIN",
                outcome="FAILED",
                client=client,
                details={"reason": "INVALID_PASSWORD", "email": normalized_email},
            )
            raise _invalid_credentials()

        now = datetime.now(UTC)
        session_id = uuid4()
        refresh_expires_at = now + timedelta(days=self._settings.refresh_token_days)
        tokens = self._tokens.issue_pair(
            tenant_id=candidate.tenant_id,
            user_id=candidate.user_id,
            session_id=session_id,
            membership_version=candidate.membership_version,
            access_expires_at=now + timedelta(minutes=self._settings.access_token_minutes),
            refresh_expires_at=refresh_expires_at,
        )
        principal = await self._store.create_refresh_session(
            candidate=candidate,
            session_id=session_id,
            token_hash=hash_refresh_token(tokens.refresh_token),
            expires_at=refresh_expires_at,
            client=client,
        )
        if principal is None:
            raise _invalid_credentials()

        return AuthResult(
            access_token=tokens.access_token,
            refresh_token=tokens.refresh_token,
            access_expires_at=tokens.access_expires_at,
            refresh_expires_at=tokens.refresh_expires_at,
            principal=principal,
        )

    async def refresh(self, *, refresh_token: str, client: RequestContext) -> AuthResult:
        claims = self._decode_refresh(refresh_token)
        new_session_id = uuid4()
        now = datetime.now(UTC)
        refresh_expires_at = now + timedelta(days=self._settings.refresh_token_days)
        new_tokens = self._tokens.issue_pair(
            tenant_id=claims.tenant_id,
            user_id=claims.user_id,
            session_id=new_session_id,
            membership_version=claims.membership_version,
            access_expires_at=now + timedelta(minutes=self._settings.access_token_minutes),
            refresh_expires_at=refresh_expires_at,
        )
        result = await self._store.rotate_refresh_session(
            tenant_id=claims.tenant_id,
            session_id=claims.session_id,
            incoming_token_hash=hash_refresh_token(refresh_token),
            new_session_id=new_session_id,
            new_token_hash=hash_refresh_token(new_tokens.refresh_token),
            new_expires_at=refresh_expires_at,
            membership_version=claims.membership_version,
            client=client,
        )
        if result.outcome is not RotationOutcome.ROTATED or result.principal is None:
            raise ApplicationError(
                "AUTH_REFRESH_REJECTED",
                "Refresh token cannot be used",
                status_code=401,
                details={"reason": result.outcome.value},
            )

        return AuthResult(
            access_token=new_tokens.access_token,
            refresh_token=new_tokens.refresh_token,
            access_expires_at=new_tokens.access_expires_at,
            refresh_expires_at=new_tokens.refresh_expires_at,
            principal=result.principal,
        )

    async def authenticate_access(self, access_token: str) -> Principal:
        try:
            claims: AccessClaims = self._tokens.decode_access(access_token)
        except Exception as exc:
            raise ApplicationError(
                "AUTH_INVALID_TOKEN",
                "Access token is invalid or expired",
                status_code=401,
            ) from exc

        principal = await self._store.load_principal(
            tenant_id=claims.tenant_id,
            user_id=claims.user_id,
            session_id=claims.session_id,
            membership_version=claims.membership_version,
        )
        if principal is None:
            raise ApplicationError(
                "AUTH_SESSION_REVOKED",
                "Session is no longer active",
                status_code=401,
            )
        return principal

    async def logout(self, *, refresh_token: str | None, client: RequestContext) -> None:
        if not refresh_token:
            return
        try:
            claims = self._tokens.decode_refresh(refresh_token)
        except Exception:
            return
        await self._store.revoke_refresh_session(
            tenant_id=claims.tenant_id,
            session_id=claims.session_id,
            token_hash=hash_refresh_token(refresh_token),
            client=client,
        )

    async def list_organizations(self, principal: Principal) -> Sequence[OrganizationRecord]:
        return await self._store.list_organizations(principal.tenant_id)

    async def create_organization(
        self,
        *,
        principal: Principal,
        name: str,
        slug: str,
        client: RequestContext,
    ) -> OrganizationRecord:
        return await self._store.create_organization(
            tenant_id=principal.tenant_id,
            name=name.strip(),
            slug=slug.strip().lower(),
            actor_user_id=principal.user_id,
            client=client,
        )

    async def list_memberships(
        self,
        *,
        principal: Principal,
        limit: int,
        offset: int,
    ) -> MembershipPage:
        return await self._store.list_memberships(
            tenant_id=principal.tenant_id,
            limit=limit,
            offset=offset,
        )

    async def create_membership(
        self,
        *,
        principal: Principal,
        organization_id: UUID | None,
        email: str,
        display_name: str,
        role: MembershipRole,
        initial_password: str | None,
        client: RequestContext,
    ) -> MembershipRecord:
        initial_hash = self._passwords.hash(initial_password) if initial_password else None
        try:
            return await self._store.create_membership(
                tenant_id=principal.tenant_id,
                organization_id=organization_id,
                email=email.strip().lower(),
                display_name=display_name.strip(),
                role=role,
                initial_password_hash=initial_hash,
                actor_user_id=principal.user_id,
                client=client,
            )
        except ApplicationError:
            raise
        except Exception as exc:
            logger.exception("membership_creation_failed")
            raise ApplicationError(
                "MEMBERSHIP_CREATE_FAILED",
                "Membership could not be created",
                status_code=409,
            ) from exc

    async def list_audit_logs(
        self,
        *,
        principal: Principal,
        limit: int,
        offset: int,
    ) -> AuditPage:
        return await self._store.list_audit_logs(
            tenant_id=principal.tenant_id,
            limit=limit,
            offset=offset,
        )

    def _decode_refresh(self, refresh_token: str) -> RefreshClaims:
        try:
            return self._tokens.decode_refresh(refresh_token)
        except Exception as exc:
            raise ApplicationError(
                "AUTH_INVALID_REFRESH",
                "Refresh token is invalid or expired",
                status_code=401,
            ) from exc


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _invalid_credentials() -> ApplicationError:
    return ApplicationError(
        "AUTH_INVALID_CREDENTIALS",
        "Tenant, email or password is incorrect",
        status_code=401,
    )
