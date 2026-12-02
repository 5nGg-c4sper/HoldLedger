from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field, field_validator, model_validator

from holdledger.api.dependencies import (
    IdentityServiceDep,
    TicketingServiceDep,
    request_context,
    require_permission,
)
from holdledger.api.schemas.identity import (
    AuditPageResponse,
    MembershipCreateRequest,
    MembershipPageResponse,
    MembershipResponse,
    OrganizationCreateRequest,
    OrganizationResponse,
)
from holdledger.api.schemas.ticketing import (
    EventResponse,
    SessionResponse,
    TicketTypeResponse,
    VenueResponse,
)
from holdledger.domain.identity import Permission, Principal

router = APIRouter(prefix="/admin", tags=["tenant administration"])

OrganizationReaders = Annotated[
    Principal,
    Depends(require_permission(Permission.ORGANIZATION_READ)),
]
OrganizationManagers = Annotated[
    Principal,
    Depends(require_permission(Permission.ORGANIZATION_MANAGE)),
]
MembershipReaders = Annotated[
    Principal,
    Depends(require_permission(Permission.MEMBERSHIP_READ)),
]
MembershipManagers = Annotated[
    Principal,
    Depends(require_permission(Permission.MEMBERSHIP_MANAGE)),
]
AuditReaders = Annotated[
    Principal,
    Depends(require_permission(Permission.AUDIT_READ)),
]
CatalogManagers = Annotated[
    Principal,
    Depends(require_permission(Permission.CATALOG_MANAGE)),
]


@router.get(
    "/organizations",
    response_model=list[OrganizationResponse],
    summary="List organizations in the authenticated tenant",
)
async def list_organizations(
    principal: OrganizationReaders,
    identity: IdentityServiceDep,
) -> list[OrganizationResponse]:
    records = await identity.list_organizations(principal)
    return [OrganizationResponse.from_record(record) for record in records]


@router.post(
    "/organizations",
    response_model=OrganizationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an organization in the authenticated tenant",
)
async def create_organization(
    payload: OrganizationCreateRequest,
    request: Request,
    principal: OrganizationManagers,
    identity: IdentityServiceDep,
) -> OrganizationResponse:
    record = await identity.create_organization(
        principal=principal,
        name=payload.name,
        slug=payload.slug,
        client=request_context(request),
    )
    return OrganizationResponse.from_record(record)


@router.get(
    "/memberships",
    response_model=MembershipPageResponse,
    summary="List tenant memberships",
)
async def list_memberships(
    principal: MembershipReaders,
    identity: IdentityServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> MembershipPageResponse:
    page = await identity.list_memberships(
        principal=principal,
        limit=limit,
        offset=offset,
    )
    return MembershipPageResponse.from_page(page, limit=limit, offset=offset)


@router.post(
    "/memberships",
    response_model=MembershipResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a user membership with an explicit tenant role",
)
async def create_membership(
    payload: MembershipCreateRequest,
    request: Request,
    principal: MembershipManagers,
    identity: IdentityServiceDep,
) -> MembershipResponse:
    record = await identity.create_membership(
        principal=principal,
        organization_id=payload.organization_id,
        email=str(payload.email),
        display_name=payload.display_name,
        role=payload.role,
        initial_password=payload.initial_password,
        client=request_context(request),
    )
    return MembershipResponse.from_record(record)


@router.get(
    "/audit-logs",
    response_model=AuditPageResponse,
    summary="Read append-only tenant audit records",
)
async def list_audit_logs(
    principal: AuditReaders,
    identity: IdentityServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditPageResponse:
    page = await identity.list_audit_logs(
        principal=principal,
        limit=limit,
        offset=offset,
    )
    return AuditPageResponse.from_page(page, limit=limit, offset=offset)


class VenueCreateRequest(BaseModel):
    organization_id: UUID
    name: str = Field(min_length=2, max_length=160)
    timezone: str = Field(default="Asia/Shanghai", min_length=1, max_length=64)
    capacity: int = Field(gt=0, le=1_000_000)


@router.post(
    "/venues",
    response_model=VenueResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_venue(
    payload: VenueCreateRequest,
    request: Request,
    principal: CatalogManagers,
    ticketing: TicketingServiceDep,
) -> VenueResponse:
    record = await ticketing.create_venue(
        principal=principal,
        organization_id=payload.organization_id,
        name=payload.name.strip(),
        timezone=payload.timezone,
        capacity=payload.capacity,
        client=request_context(request),
    )
    return VenueResponse.from_record(record)


class EventCreateRequest(BaseModel):
    organization_id: UUID
    venue_id: UUID
    title: str = Field(min_length=2, max_length=180)
    slug: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9-]+$")
    description: str | None = Field(default=None, max_length=5000)
    status: Literal["DRAFT", "PUBLISHED"] = "PUBLISHED"


@router.post(
    "/events",
    response_model=EventResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_event(
    payload: EventCreateRequest,
    request: Request,
    principal: CatalogManagers,
    ticketing: TicketingServiceDep,
) -> EventResponse:
    record = await ticketing.create_event(
        principal=principal,
        organization_id=payload.organization_id,
        venue_id=payload.venue_id,
        title=payload.title.strip(),
        slug=payload.slug,
        description=payload.description,
        status=payload.status,
        client=request_context(request),
    )
    return EventResponse.from_record(record)


class SessionCreateRequest(BaseModel):
    event_id: UUID
    starts_at: datetime
    ends_at: datetime
    sales_start_at: datetime
    sales_end_at: datetime

    @field_validator("starts_at", "ends_at", "sales_start_at", "sales_end_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("datetime values must include a timezone")
        return value

    @model_validator(mode="after")
    def validate_windows(self) -> "SessionCreateRequest":
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        if self.sales_end_at <= self.sales_start_at:
            raise ValueError("sales_end_at must be after sales_start_at")
        if self.sales_end_at > self.starts_at:
            raise ValueError("sales must end before the session starts")
        return self


@router.post(
    "/sessions",
    response_model=SessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_session(
    payload: SessionCreateRequest,
    request: Request,
    principal: CatalogManagers,
    ticketing: TicketingServiceDep,
) -> SessionResponse:
    record = await ticketing.create_session(
        principal=principal,
        event_id=payload.event_id,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
        sales_start_at=payload.sales_start_at,
        sales_end_at=payload.sales_end_at,
        client=request_context(request),
    )
    return SessionResponse.from_record(record)


class TicketTypeCreateRequest(BaseModel):
    session_id: UUID
    name: str = Field(min_length=1, max_length=100)
    price_minor: int = Field(ge=0, le=100_000_000)
    currency: str = Field(default="CNY", min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    capacity: int = Field(gt=0, le=1_000_000)


@router.post(
    "/ticket-types",
    response_model=TicketTypeResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_ticket_type(
    payload: TicketTypeCreateRequest,
    request: Request,
    principal: CatalogManagers,
    ticketing: TicketingServiceDep,
) -> TicketTypeResponse:
    record = await ticketing.create_ticket_type(
        principal=principal,
        session_id=payload.session_id,
        name=payload.name.strip(),
        price_minor=payload.price_minor,
        currency=payload.currency,
        capacity=payload.capacity,
        client=request_context(request),
    )
    return TicketTypeResponse.from_record(record)
