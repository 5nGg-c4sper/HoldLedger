import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from holdledger.application.errors import ApplicationError
from holdledger.application.identity import RequestContext
from holdledger.domain.identity import Principal
from holdledger.domain.ticketing import OrderLineRequest, OrderStatus


@dataclass(frozen=True, slots=True)
class VenueRecord:
    id: UUID
    organization_id: UUID
    name: str
    timezone: str
    capacity: int
    created_at: datetime


@dataclass(frozen=True, slots=True)
class EventRecord:
    id: UUID
    organization_id: UUID
    venue_id: UUID
    venue_name: str
    title: str
    slug: str
    description: str | None
    status: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class TicketTypeRecord:
    id: UUID
    session_id: UUID
    name: str
    price_minor: int
    currency: str
    status: str
    capacity: int
    reserved_qty: int
    sold_qty: int

    @property
    def available_qty(self) -> int:
        return self.capacity - self.reserved_qty - self.sold_qty


@dataclass(frozen=True, slots=True)
class SessionRecord:
    id: UUID
    event_id: UUID
    event_title: str
    venue_name: str
    starts_at: datetime
    ends_at: datetime
    sales_start_at: datetime
    sales_end_at: datetime
    status: str
    ticket_types: Sequence[TicketTypeRecord]


@dataclass(frozen=True, slots=True)
class CatalogRecord:
    venues: Sequence[VenueRecord]
    events: Sequence[EventRecord]
    sessions: Sequence[SessionRecord]


@dataclass(frozen=True, slots=True)
class OrderItemRecord:
    ticket_type_id: UUID
    session_id: UUID
    ticket_name: str
    session_starts_at: datetime
    quantity: int
    unit_price_minor: int
    subtotal_minor: int


@dataclass(frozen=True, slots=True)
class OrderRecord:
    id: UUID
    order_no: str
    status: OrderStatus
    currency: str
    total_minor: int
    expires_at: datetime
    created_at: datetime
    items: Sequence[OrderItemRecord]


@dataclass(frozen=True, slots=True)
class OrderPage:
    items: Sequence[OrderRecord]
    total: int


@dataclass(frozen=True, slots=True)
class CreateOrderResult:
    order: OrderRecord
    replayed: bool


class TicketingStore(Protocol):
    async def create_venue(
        self,
        *,
        tenant_id: UUID,
        organization_id: UUID,
        name: str,
        timezone: str,
        capacity: int,
        actor_user_id: UUID,
        client: RequestContext,
    ) -> VenueRecord: ...

    async def create_event(
        self,
        *,
        tenant_id: UUID,
        organization_id: UUID,
        venue_id: UUID,
        title: str,
        slug: str,
        description: str | None,
        status: str,
        actor_user_id: UUID,
        client: RequestContext,
    ) -> EventRecord: ...

    async def create_session(
        self,
        *,
        tenant_id: UUID,
        event_id: UUID,
        starts_at: datetime,
        ends_at: datetime,
        sales_start_at: datetime,
        sales_end_at: datetime,
        actor_user_id: UUID,
        client: RequestContext,
    ) -> SessionRecord: ...

    async def create_ticket_type(
        self,
        *,
        tenant_id: UUID,
        session_id: UUID,
        name: str,
        price_minor: int,
        currency: str,
        capacity: int,
        actor_user_id: UUID,
        client: RequestContext,
    ) -> TicketTypeRecord: ...

    async def catalog(self, tenant_id: UUID) -> CatalogRecord: ...

    async def create_order(
        self,
        *,
        principal: Principal,
        idempotency_key: str,
        request_hash: str,
        lines: Sequence[OrderLineRequest],
        expires_at: datetime,
        client: RequestContext,
    ) -> CreateOrderResult: ...

    async def list_orders(
        self,
        *,
        tenant_id: UUID,
        limit: int,
        offset: int,
    ) -> OrderPage: ...

    async def get_order(self, *, tenant_id: UUID, order_id: UUID) -> OrderRecord: ...

    async def cancel_order(
        self,
        *,
        principal: Principal,
        order_id: UUID,
        client: RequestContext,
    ) -> OrderRecord: ...

    async def expire_pending_orders(self, *, tenant_id: UUID, limit: int = 100) -> int: ...

    async def expire_all_tenants(self, *, limit_per_tenant: int = 100) -> int: ...


class TicketingService:
    def __init__(self, store: TicketingStore) -> None:
        self._store = store

    async def create_order(
        self,
        *,
        principal: Principal,
        idempotency_key: str,
        lines: Sequence[OrderLineRequest],
        expires_at: datetime,
        client: RequestContext,
    ) -> CreateOrderResult:
        key = idempotency_key.strip()
        if not key:
            raise ApplicationError(
                "IDEMPOTENCY_KEY_REQUIRED",
                "Idempotency-Key header is required",
                status_code=422,
            )
        normalized = sorted(
            (
                {"ticket_type_id": str(line.ticket_type_id), "quantity": line.quantity}
                for line in lines
            ),
            key=lambda item: item["ticket_type_id"],
        )
        request_hash = hashlib.sha256(
            json.dumps(normalized, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        return await self._store.create_order(
            principal=principal,
            idempotency_key=key,
            request_hash=request_hash,
            lines=lines,
            expires_at=expires_at,
            client=client,
        )

    async def create_venue(self, *, principal: Principal, **values) -> VenueRecord:
        return await self._store.create_venue(
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            **values,
        )

    async def create_event(self, *, principal: Principal, **values) -> EventRecord:
        return await self._store.create_event(
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            **values,
        )

    async def create_session(self, *, principal: Principal, **values) -> SessionRecord:
        return await self._store.create_session(
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            **values,
        )

    async def create_ticket_type(
        self,
        *,
        principal: Principal,
        **values,
    ) -> TicketTypeRecord:
        return await self._store.create_ticket_type(
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            **values,
        )

    async def catalog(self, principal: Principal) -> CatalogRecord:
        return await self._store.catalog(principal.tenant_id)

    async def list_orders(
        self,
        *,
        principal: Principal,
        limit: int,
        offset: int,
    ) -> OrderPage:
        return await self._store.list_orders(
            tenant_id=principal.tenant_id,
            limit=limit,
            offset=offset,
        )

    async def get_order(self, *, principal: Principal, order_id: UUID) -> OrderRecord:
        return await self._store.get_order(tenant_id=principal.tenant_id, order_id=order_id)

    async def cancel_order(
        self,
        *,
        principal: Principal,
        order_id: UUID,
        client: RequestContext,
    ) -> OrderRecord:
        return await self._store.cancel_order(
            principal=principal,
            order_id=order_id,
            client=client,
        )

    async def expire_pending_orders(self, *, tenant_id: UUID, limit: int = 100) -> int:
        return await self._store.expire_pending_orders(tenant_id=tenant_id, limit=limit)

    async def expire_all_tenants(self, *, limit_per_tenant: int = 100) -> int:
        return await self._store.expire_all_tenants(limit_per_tenant=limit_per_tenant)
