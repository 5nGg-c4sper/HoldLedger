from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from holdledger.application.errors import ApplicationError
from holdledger.application.identity import (
    AuditPage,
    AuditRecord,
    LoginCandidate,
    MembershipPage,
    MembershipRecord,
    OrganizationRecord,
    Principal,
    RequestContext,
    RotationOutcome,
    RotationResult,
)
from holdledger.domain.identity import ROLE_PERMISSIONS, MembershipRole
from holdledger.infrastructure.db.models import (
    AuditLog,
    Membership,
    Organization,
    RefreshSession,
    Tenant,
    User,
)


class SqlIdentityStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._sessions = async_sessionmaker(engine, expire_on_commit=False)

    @asynccontextmanager
    async def _tenant_session(self, tenant_id: UUID) -> AsyncIterator[AsyncSession]:
        async with self._sessions() as session:
            async with session.begin():
                await session.execute(
                    text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
                    {"tenant_id": str(tenant_id)},
                )
                yield session

    async def find_login_candidate(
        self,
        tenant_slug: str,
        email: str,
    ) -> LoginCandidate | None:
        async with self._sessions() as session:
            async with session.begin():
                tenant = await session.scalar(
                    select(Tenant).where(
                        Tenant.slug == tenant_slug,
                        Tenant.status == "ACTIVE",
                    )
                )
                if tenant is None:
                    return None
                await _set_tenant(session, tenant.id)
                row = (
                    await session.execute(
                        select(User, Membership, Organization)
                        .join(Membership, Membership.user_id == User.id)
                        .outerjoin(
                            Organization,
                            (Organization.id == Membership.organization_id)
                            & (Organization.tenant_id == Membership.tenant_id),
                        )
                        .where(
                            User.email == email,
                            User.is_active.is_(True),
                            Membership.tenant_id == tenant.id,
                            Membership.status == "ACTIVE",
                        )
                    )
                ).first()
                if row is None:
                    return None
                user, membership, organization = row
                return LoginCandidate(
                    tenant_id=tenant.id,
                    tenant_slug=tenant.slug,
                    tenant_name=tenant.name,
                    user_id=user.id,
                    email=user.email,
                    display_name=user.display_name,
                    password_hash=user.password_hash,
                    membership_id=membership.id,
                    organization_id=organization.id if organization else None,
                    organization_name=organization.name if organization else None,
                    role=MembershipRole(membership.role),
                    membership_version=membership.version,
                )

    async def record_auth_event(
        self,
        *,
        tenant_id: UUID,
        actor_user_id: UUID | None,
        action: str,
        outcome: str,
        client: RequestContext,
        details: dict,
    ) -> None:
        async with self._tenant_session(tenant_id) as session:
            session.add(
                _audit_log(
                    tenant_id=tenant_id,
                    actor_user_id=actor_user_id,
                    action=action,
                    resource_type="auth",
                    outcome=outcome,
                    client=client,
                    details=details,
                )
            )

    async def create_refresh_session(
        self,
        *,
        candidate: LoginCandidate,
        session_id: UUID,
        token_hash: str,
        expires_at: datetime,
        client: RequestContext,
    ) -> Principal | None:
        async with self._tenant_session(candidate.tenant_id) as session:
            row = await _load_identity_row(
                session,
                tenant_id=candidate.tenant_id,
                user_id=candidate.user_id,
                membership_id=candidate.membership_id,
            )
            if row is None:
                return None
            principal = _principal_from_row(row, candidate.tenant_slug, candidate.tenant_name)
            session.add(
                RefreshSession(
                    id=session_id,
                    tenant_id=candidate.tenant_id,
                    membership_id=candidate.membership_id,
                    user_id=candidate.user_id,
                    family_id=uuid4(),
                    token_hash=token_hash,
                    expires_at=expires_at,
                    ip_address=client.ip_address,
                    user_agent=client.user_agent,
                )
            )
            session.add(
                _audit_log(
                    tenant_id=candidate.tenant_id,
                    actor_user_id=candidate.user_id,
                    action="AUTH_LOGIN",
                    resource_type="auth_session",
                    resource_id=session_id,
                    outcome="SUCCESS",
                    client=client,
                    details={"email": candidate.email, "role": candidate.role.value},
                )
            )
            return principal

    async def load_principal(
        self,
        *,
        tenant_id: UUID,
        user_id: UUID,
        session_id: UUID,
        membership_version: int,
    ) -> Principal | None:
        async with self._tenant_session(tenant_id) as session:
            row = (
                await session.execute(
                    select(User, Membership, Organization, RefreshSession, Tenant)
                    .join(Membership, Membership.user_id == User.id)
                    .join(Tenant, Tenant.id == Membership.tenant_id)
                    .join(
                        RefreshSession,
                        (RefreshSession.membership_id == Membership.id)
                        & (RefreshSession.tenant_id == Membership.tenant_id),
                    )
                    .outerjoin(
                        Organization,
                        (Organization.id == Membership.organization_id)
                        & (Organization.tenant_id == Membership.tenant_id),
                    )
                    .where(
                        RefreshSession.id == session_id,
                        RefreshSession.user_id == user_id,
                        RefreshSession.tenant_id == tenant_id,
                        RefreshSession.revoked_at.is_(None),
                        RefreshSession.expires_at > datetime.now(UTC),
                        Membership.version == membership_version,
                        Membership.status == "ACTIVE",
                        User.is_active.is_(True),
                    )
                )
            ).first()
            return _principal_from_row(row) if row else None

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
    ) -> RotationResult:
        async with self._tenant_session(tenant_id) as session:
            current = await session.scalar(
                select(RefreshSession).where(RefreshSession.id == session_id).with_for_update()
            )
            if current is None or current.token_hash != incoming_token_hash:
                return RotationResult(outcome=RotationOutcome.INVALID)

            now = datetime.now(UTC)
            if current.revoked_at is not None:
                if current.revoke_reason == "ROTATED":
                    await self._revoke_family(session, current.family_id, now, "TOKEN_REUSE")
                    session.add(
                        _audit_log(
                            tenant_id=tenant_id,
                            actor_user_id=current.user_id,
                            action="AUTH_REFRESH_REUSE",
                            resource_type="auth_session",
                            resource_id=current.id,
                            outcome="DENIED",
                            client=client,
                            details={"family_id": str(current.family_id)},
                        )
                    )
                    return RotationResult(outcome=RotationOutcome.REUSE_DETECTED)
                return RotationResult(outcome=RotationOutcome.REVOKED)
            if current.expires_at <= now:
                current.revoked_at = now
                current.revoke_reason = "EXPIRED"
                return RotationResult(outcome=RotationOutcome.EXPIRED)

            row = await _load_identity_row(
                session,
                tenant_id=tenant_id,
                user_id=current.user_id,
                membership_id=current.membership_id,
            )
            if row is None:
                current.revoked_at = now
                current.revoke_reason = "IDENTITY_DISABLED"
                return RotationResult(outcome=RotationOutcome.REVOKED)
            principal = _principal_from_row(row)
            if principal.membership_version != membership_version:
                current.revoked_at = now
                current.revoke_reason = "MEMBERSHIP_CHANGED"
                return RotationResult(outcome=RotationOutcome.REVOKED)

            new_session = RefreshSession(
                id=new_session_id,
                tenant_id=tenant_id,
                membership_id=current.membership_id,
                user_id=current.user_id,
                family_id=current.family_id,
                token_hash=new_token_hash,
                expires_at=new_expires_at,
                ip_address=client.ip_address,
                user_agent=client.user_agent,
            )
            session.add(new_session)
            await session.flush()
            current.revoked_at = now
            current.revoke_reason = "ROTATED"
            current.replaced_by_id = new_session_id
            current.last_used_at = now
            session.add(
                _audit_log(
                    tenant_id=tenant_id,
                    actor_user_id=current.user_id,
                    action="AUTH_REFRESH",
                    resource_type="auth_session",
                    resource_id=new_session_id,
                    outcome="SUCCESS",
                    client=client,
                    details={"previous_session_id": str(current.id)},
                )
            )
            return RotationResult(outcome=RotationOutcome.ROTATED, principal=principal)

    async def revoke_refresh_session(
        self,
        *,
        tenant_id: UUID,
        session_id: UUID,
        token_hash: str,
        client: RequestContext,
    ) -> bool:
        async with self._tenant_session(tenant_id) as session:
            current = await session.scalar(
                select(RefreshSession).where(RefreshSession.id == session_id).with_for_update()
            )
            if (
                current is None
                or current.token_hash != token_hash
                or current.revoked_at is not None
            ):
                return False
            current.revoked_at = datetime.now(UTC)
            current.revoke_reason = "LOGOUT"
            session.add(
                _audit_log(
                    tenant_id=tenant_id,
                    actor_user_id=current.user_id,
                    action="AUTH_LOGOUT",
                    resource_type="auth_session",
                    resource_id=current.id,
                    outcome="SUCCESS",
                    client=client,
                    details={},
                )
            )
            return True

    async def list_organizations(self, tenant_id: UUID) -> Sequence[OrganizationRecord]:
        async with self._tenant_session(tenant_id) as session:
            organizations = (
                await session.scalars(
                    select(Organization)
                    .where(Organization.tenant_id == tenant_id)
                    .order_by(Organization.created_at, Organization.id)
                )
            ).all()
            return [
                OrganizationRecord(
                    id=item.id,
                    name=item.name,
                    slug=item.slug,
                    status=item.status,
                    created_at=item.created_at,
                )
                for item in organizations
            ]

    async def create_organization(
        self,
        *,
        tenant_id: UUID,
        name: str,
        slug: str,
        actor_user_id: UUID,
        client: RequestContext,
    ) -> OrganizationRecord:
        async with self._tenant_session(tenant_id) as session:
            organization = Organization(tenant_id=tenant_id, name=name, slug=slug)
            session.add(organization)
            try:
                await session.flush()
            except IntegrityError as exc:
                raise ApplicationError(
                    "ORGANIZATION_SLUG_EXISTS",
                    "An organization with this slug already exists",
                    status_code=409,
                ) from exc
            session.add(
                _audit_log(
                    tenant_id=tenant_id,
                    actor_user_id=actor_user_id,
                    action="ORGANIZATION_CREATE",
                    resource_type="organization",
                    resource_id=organization.id,
                    outcome="SUCCESS",
                    client=client,
                    details={"name": name, "slug": slug},
                )
            )
            return OrganizationRecord(
                id=organization.id,
                name=organization.name,
                slug=organization.slug,
                status=organization.status,
                created_at=organization.created_at,
            )

    async def list_memberships(
        self,
        *,
        tenant_id: UUID,
        limit: int,
        offset: int,
    ) -> MembershipPage:
        async with self._tenant_session(tenant_id) as session:
            total = await session.scalar(
                select(func.count())
                .select_from(Membership)
                .where(Membership.tenant_id == tenant_id)
            )
            rows = (
                await session.execute(
                    select(Membership, User, Organization)
                    .join(User, User.id == Membership.user_id)
                    .outerjoin(
                        Organization,
                        (Organization.id == Membership.organization_id)
                        & (Organization.tenant_id == Membership.tenant_id),
                    )
                    .where(Membership.tenant_id == tenant_id)
                    .order_by(Membership.created_at, Membership.id)
                    .limit(limit)
                    .offset(offset)
                )
            ).all()
            return MembershipPage(
                items=[_membership_record(*row) for row in rows],
                total=total or 0,
            )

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
    ) -> MembershipRecord:
        async with self._tenant_session(tenant_id) as session:
            organization = None
            if organization_id is not None:
                organization = await session.scalar(
                    select(Organization).where(
                        Organization.id == organization_id,
                        Organization.tenant_id == tenant_id,
                        Organization.status == "ACTIVE",
                    )
                )
                if organization is None:
                    raise ApplicationError(
                        "ORGANIZATION_NOT_FOUND",
                        "Organization was not found in this tenant",
                        status_code=404,
                    )

            user = await session.scalar(select(User).where(User.email == email))
            if user is None:
                if not initial_password_hash:
                    raise ApplicationError(
                        "INITIAL_PASSWORD_REQUIRED",
                        "A password is required when creating a new user",
                        status_code=422,
                    )
                user = User(
                    email=email,
                    display_name=display_name,
                    password_hash=initial_password_hash,
                )
                session.add(user)
                await session.flush()
            elif not user.is_active:
                raise ApplicationError(
                    "USER_DISABLED",
                    "User account is disabled",
                    status_code=409,
                )

            existing = await session.scalar(
                select(Membership).where(
                    Membership.tenant_id == tenant_id,
                    Membership.user_id == user.id,
                )
            )
            if existing is not None:
                raise ApplicationError(
                    "MEMBERSHIP_EXISTS",
                    "User already belongs to this tenant",
                    status_code=409,
                )

            membership = Membership(
                tenant_id=tenant_id,
                organization_id=organization.id if organization else None,
                user_id=user.id,
                role=role.value,
            )
            session.add(membership)
            await session.flush()
            session.add(
                _audit_log(
                    tenant_id=tenant_id,
                    actor_user_id=actor_user_id,
                    action="MEMBERSHIP_CREATE",
                    resource_type="membership",
                    resource_id=membership.id,
                    outcome="SUCCESS",
                    client=client,
                    details={"user_id": str(user.id), "role": role.value},
                )
            )
            return _membership_record(membership, user, organization)

    async def list_audit_logs(
        self,
        *,
        tenant_id: UUID,
        limit: int,
        offset: int,
    ) -> AuditPage:
        async with self._tenant_session(tenant_id) as session:
            total = await session.scalar(
                select(func.count()).select_from(AuditLog).where(AuditLog.tenant_id == tenant_id)
            )
            rows = (
                await session.execute(
                    select(AuditLog, User.email)
                    .outerjoin(User, User.id == AuditLog.actor_user_id)
                    .where(AuditLog.tenant_id == tenant_id)
                    .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                    .limit(limit)
                    .offset(offset)
                )
            ).all()
            return AuditPage(
                items=[
                    AuditRecord(
                        id=audit.id,
                        actor_email=actor_email,
                        action=audit.action,
                        resource_type=audit.resource_type,
                        resource_id=audit.resource_id,
                        outcome=audit.outcome,
                        request_id=audit.request_id,
                        trace_id=audit.trace_id,
                        details=audit.details,
                        created_at=audit.created_at,
                    )
                    for audit, actor_email in rows
                ],
                total=total or 0,
            )

    async def _revoke_family(
        self,
        session: AsyncSession,
        family_id: UUID,
        now: datetime,
        reason: str,
    ) -> None:
        await session.execute(
            update(RefreshSession)
            .where(
                RefreshSession.family_id == family_id,
                RefreshSession.revoked_at.is_(None),
            )
            .values(revoked_at=now, revoke_reason=reason)
        )


async def _set_tenant(session: AsyncSession, tenant_id: UUID) -> None:
    await session.execute(
        text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
        {"tenant_id": str(tenant_id)},
    )


async def _load_identity_row(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    user_id: UUID,
    membership_id: UUID,
):
    return (
        await session.execute(
            select(User, Membership, Organization, Tenant)
            .join(Membership, Membership.user_id == User.id)
            .join(Tenant, Tenant.id == Membership.tenant_id)
            .outerjoin(
                Organization,
                (Organization.id == Membership.organization_id)
                & (Organization.tenant_id == Membership.tenant_id),
            )
            .where(
                User.id == user_id,
                User.is_active.is_(True),
                Membership.id == membership_id,
                Membership.tenant_id == tenant_id,
                Membership.status == "ACTIVE",
            )
        )
    ).first()


def _principal_from_row(
    row,
    tenant_slug: str | None = None,
    tenant_name: str | None = None,
) -> Principal:
    user, membership, organization, *_ = row
    tenant = next((item for item in row if isinstance(item, Tenant)), None)
    role = MembershipRole(membership.role)
    return Principal(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        tenant_id=membership.tenant_id,
        tenant_slug=tenant.slug if tenant else (tenant_slug or ""),
        tenant_name=tenant.name if tenant else (tenant_name or ""),
        membership_id=membership.id,
        organization_id=organization.id if organization else None,
        organization_name=organization.name if organization else None,
        role=role,
        membership_version=membership.version,
        permissions=ROLE_PERMISSIONS[role],
    )


def _membership_record(membership: Membership, user: User, organization: Organization | None):
    return MembershipRecord(
        id=membership.id,
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=MembershipRole(membership.role),
        status=membership.status,
        organization_id=organization.id if organization else None,
        organization_name=organization.name if organization else None,
        version=membership.version,
        created_at=membership.created_at,
    )


def _audit_log(
    *,
    tenant_id: UUID,
    actor_user_id: UUID | None,
    action: str,
    resource_type: str,
    outcome: str,
    client: RequestContext,
    details: dict,
    resource_id: UUID | None = None,
) -> AuditLog:
    return AuditLog(
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        request_id=client.request_id,
        trace_id=client.trace_id,
        ip_address=client.ip_address,
        user_agent=client.user_agent,
        details=details,
    )
