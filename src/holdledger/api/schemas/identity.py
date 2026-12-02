from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator

from holdledger.application.identity import (
    AuditPage,
    AuditRecord,
    MembershipPage,
    MembershipRecord,
    OrganizationRecord,
    Principal,
)
from holdledger.domain.identity import MembershipRole, Permission


class LoginRequest(BaseModel):
    tenant_slug: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9-]+$")
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

    @field_validator("tenant_slug")
    @classmethod
    def normalize_tenant_slug(cls, value: str) -> str:
        return value.strip().lower()


class PrincipalResponse(BaseModel):
    user_id: UUID
    email: str
    display_name: str
    tenant_id: UUID
    tenant_slug: str
    tenant_name: str
    membership_id: UUID
    organization_id: UUID | None
    organization_name: str | None
    role: MembershipRole
    permissions: list[Permission]

    @classmethod
    def from_principal(cls, principal: Principal) -> "PrincipalResponse":
        return cls(
            user_id=principal.user_id,
            email=principal.email,
            display_name=principal.display_name,
            tenant_id=principal.tenant_id,
            tenant_slug=principal.tenant_slug,
            tenant_name=principal.tenant_name,
            membership_id=principal.membership_id,
            organization_id=principal.organization_id,
            organization_name=principal.organization_name,
            role=principal.role,
            permissions=sorted(principal.permissions),
        )


class AuthResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime
    user: PrincipalResponse


class OrganizationCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    slug: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9-]+$")

    @field_validator("name", "slug")
    @classmethod
    def strip_values(cls, value: str) -> str:
        return value.strip()


class OrganizationResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    status: str
    created_at: datetime

    @classmethod
    def from_record(cls, record: OrganizationRecord) -> "OrganizationResponse":
        return cls(
            id=record.id,
            name=record.name,
            slug=record.slug,
            status=record.status,
            created_at=record.created_at,
        )


class MembershipCreateRequest(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=2, max_length=120)
    role: MembershipRole
    organization_id: UUID | None = None
    initial_password: str | None = Field(default=None, min_length=12, max_length=128)

    @field_validator("display_name")
    @classmethod
    def strip_display_name(cls, value: str) -> str:
        return value.strip()


class MembershipResponse(BaseModel):
    id: UUID
    user_id: UUID
    email: str
    display_name: str
    role: MembershipRole
    status: str
    organization_id: UUID | None
    organization_name: str | None
    created_at: datetime

    @classmethod
    def from_record(cls, record: MembershipRecord) -> "MembershipResponse":
        return cls(
            id=record.id,
            user_id=record.user_id,
            email=record.email,
            display_name=record.display_name,
            role=record.role,
            status=record.status,
            organization_id=record.organization_id,
            organization_name=record.organization_name,
            created_at=record.created_at,
        )


class MembershipPageResponse(BaseModel):
    items: list[MembershipResponse]
    total: int
    limit: int
    offset: int

    @classmethod
    def from_page(
        cls,
        page: MembershipPage,
        *,
        limit: int,
        offset: int,
    ) -> "MembershipPageResponse":
        return cls(
            items=[MembershipResponse.from_record(item) for item in page.items],
            total=page.total,
            limit=limit,
            offset=offset,
        )


class AuditResponse(BaseModel):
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

    @classmethod
    def from_record(cls, record: AuditRecord) -> "AuditResponse":
        return cls(
            id=record.id,
            actor_email=record.actor_email,
            action=record.action,
            resource_type=record.resource_type,
            resource_id=record.resource_id,
            outcome=record.outcome,
            request_id=record.request_id,
            trace_id=record.trace_id,
            details=record.details,
            created_at=record.created_at,
        )


class AuditPageResponse(BaseModel):
    items: list[AuditResponse]
    total: int
    limit: int
    offset: int

    @classmethod
    def from_page(
        cls,
        page: AuditPage,
        *,
        limit: int,
        offset: int,
    ) -> "AuditPageResponse":
        return cls(
            items=[AuditResponse.from_record(item) for item in page.items],
            total=page.total,
            limit=limit,
            offset=offset,
        )
