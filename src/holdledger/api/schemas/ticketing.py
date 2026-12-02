from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from holdledger.application.ticketing import (
    CatalogRecord,
    EventRecord,
    OrderItemRecord,
    OrderPage,
    OrderRecord,
    SessionRecord,
    TicketTypeRecord,
    VenueRecord,
)
from holdledger.domain.ticketing import OrderStatus


class VenueResponse(BaseModel):
    id: UUID
    organization_id: UUID
    name: str
    timezone: str
    capacity: int
    created_at: datetime

    @classmethod
    def from_record(cls, record: VenueRecord) -> "VenueResponse":
        return cls(
            id=record.id,
            organization_id=record.organization_id,
            name=record.name,
            timezone=record.timezone,
            capacity=record.capacity,
            created_at=record.created_at,
        )


class EventResponse(BaseModel):
    id: UUID
    organization_id: UUID
    venue_id: UUID
    venue_name: str
    title: str
    slug: str
    description: str | None
    status: str
    created_at: datetime

    @classmethod
    def from_record(cls, record: EventRecord) -> "EventResponse":
        return cls(
            id=record.id,
            organization_id=record.organization_id,
            venue_id=record.venue_id,
            venue_name=record.venue_name,
            title=record.title,
            slug=record.slug,
            description=record.description,
            status=record.status,
            created_at=record.created_at,
        )


class TicketTypeResponse(BaseModel):
    id: UUID
    session_id: UUID
    name: str
    price_minor: int
    currency: str
    status: str
    capacity: int
    reserved_qty: int
    sold_qty: int
    available_qty: int

    @classmethod
    def from_record(cls, record: TicketTypeRecord) -> "TicketTypeResponse":
        return cls(
            id=record.id,
            session_id=record.session_id,
            name=record.name,
            price_minor=record.price_minor,
            currency=record.currency,
            status=record.status,
            capacity=record.capacity,
            reserved_qty=record.reserved_qty,
            sold_qty=record.sold_qty,
            available_qty=record.available_qty,
        )


class SessionResponse(BaseModel):
    id: UUID
    event_id: UUID
    event_title: str
    venue_name: str
    starts_at: datetime
    ends_at: datetime
    sales_start_at: datetime
    sales_end_at: datetime
    status: str
    ticket_types: list[TicketTypeResponse]

    @classmethod
    def from_record(cls, record: SessionRecord) -> "SessionResponse":
        return cls(
            id=record.id,
            event_id=record.event_id,
            event_title=record.event_title,
            venue_name=record.venue_name,
            starts_at=record.starts_at,
            ends_at=record.ends_at,
            sales_start_at=record.sales_start_at,
            sales_end_at=record.sales_end_at,
            status=record.status,
            ticket_types=[TicketTypeResponse.from_record(ticket) for ticket in record.ticket_types],
        )


class CatalogResponse(BaseModel):
    venues: list[VenueResponse]
    events: list[EventResponse]
    sessions: list[SessionResponse]

    @classmethod
    def from_record(cls, record: CatalogRecord) -> "CatalogResponse":
        return cls(
            venues=[VenueResponse.from_record(venue) for venue in record.venues],
            events=[EventResponse.from_record(event) for event in record.events],
            sessions=[SessionResponse.from_record(session) for session in record.sessions],
        )


class OrderLineRequestSchema(BaseModel):
    ticket_type_id: UUID
    quantity: int = Field(ge=1, le=50)


class OrderCreateRequest(BaseModel):
    items: list[OrderLineRequestSchema] = Field(min_length=1, max_length=10)


class OrderItemResponse(BaseModel):
    ticket_type_id: UUID
    session_id: UUID
    ticket_name: str
    session_starts_at: datetime
    quantity: int
    unit_price_minor: int
    subtotal_minor: int

    @classmethod
    def from_record(cls, record: OrderItemRecord) -> "OrderItemResponse":
        return cls(
            ticket_type_id=record.ticket_type_id,
            session_id=record.session_id,
            ticket_name=record.ticket_name,
            session_starts_at=record.session_starts_at,
            quantity=record.quantity,
            unit_price_minor=record.unit_price_minor,
            subtotal_minor=record.subtotal_minor,
        )


class OrderResponse(BaseModel):
    id: UUID
    order_no: str
    status: OrderStatus
    currency: str
    total_minor: int
    expires_at: datetime
    created_at: datetime
    items: list[OrderItemResponse]

    @classmethod
    def from_record(cls, record: OrderRecord) -> "OrderResponse":
        return cls(
            id=record.id,
            order_no=record.order_no,
            status=record.status,
            currency=record.currency,
            total_minor=record.total_minor,
            expires_at=record.expires_at,
            created_at=record.created_at,
            items=[OrderItemResponse.from_record(item) for item in record.items],
        )


class OrderPageResponse(BaseModel):
    items: list[OrderResponse]
    total: int
    limit: int
    offset: int

    @classmethod
    def from_page(
        cls,
        page: OrderPage,
        *,
        limit: int,
        offset: int,
    ) -> "OrderPageResponse":
        return cls(
            items=[OrderResponse.from_record(order) for order in page.items],
            total=page.total,
            limit=limit,
            offset=offset,
        )
