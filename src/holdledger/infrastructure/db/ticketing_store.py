import hashlib
import secrets
from collections import defaultdict
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from holdledger.application.errors import ApplicationError
from holdledger.application.identity import RequestContext
from holdledger.application.ticketing import (
    CatalogRecord,
    CreateOrderResult,
    EventRecord,
    OrderItemRecord,
    OrderPage,
    OrderRecord,
    SessionRecord,
    TicketTypeRecord,
    VenueRecord,
)
from holdledger.domain.identity import Principal
from holdledger.domain.ticketing import (
    InventoryMovementType,
    OrderLineRequest,
    OrderStatus,
    ensure_transition,
)
from holdledger.infrastructure.db.models import (
    AuditLog,
    Event,
    EventSession,
    IdempotencyRecord,
    Inventory,
    InventoryMovement,
    Order,
    OrderItem,
    Organization,
    OutboxEvent,
    Tenant,
    TicketType,
    Venue,
)
from holdledger.infrastructure.observability.metrics import record_inventory_conflict


class SqlTicketingStore:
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
    ) -> VenueRecord:
        async with self._tenant_session(tenant_id) as session:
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
            venue = Venue(
                tenant_id=tenant_id,
                organization_id=organization_id,
                name=name,
                timezone=timezone,
                capacity=capacity,
            )
            session.add(venue)
            await session.flush()
            session.add(
                _audit(
                    tenant_id,
                    actor_user_id,
                    "VENUE_CREATE",
                    "venue",
                    venue.id,
                    client,
                    {"name": name, "capacity": capacity},
                )
            )
            return VenueRecord(
                id=venue.id,
                organization_id=venue.organization_id,
                name=venue.name,
                timezone=venue.timezone,
                capacity=venue.capacity,
                created_at=venue.created_at,
            )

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
    ) -> EventRecord:
        async with self._tenant_session(tenant_id) as session:
            venue = await session.scalar(
                select(Venue).where(
                    Venue.id == venue_id,
                    Venue.tenant_id == tenant_id,
                    Venue.organization_id == organization_id,
                )
            )
            if venue is None:
                raise ApplicationError(
                    "VENUE_NOT_FOUND",
                    "Venue was not found for this organization",
                    status_code=404,
                )
            event = Event(
                tenant_id=tenant_id,
                organization_id=organization_id,
                venue_id=venue_id,
                title=title,
                slug=slug,
                description=description,
                status=status,
            )
            session.add(event)
            try:
                await session.flush()
            except IntegrityError as exc:
                raise ApplicationError(
                    "EVENT_SLUG_EXISTS",
                    "An event with this slug already exists",
                    status_code=409,
                ) from exc
            session.add(
                _audit(
                    tenant_id,
                    actor_user_id,
                    "EVENT_CREATE",
                    "event",
                    event.id,
                    client,
                    {"title": title, "venue_id": str(venue_id)},
                )
            )
            return _event_record(event, venue)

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
    ) -> SessionRecord:
        async with self._tenant_session(tenant_id) as session:
            row = (
                await session.execute(
                    select(Event, Venue)
                    .join(
                        Venue,
                        (Venue.id == Event.venue_id) & (Venue.tenant_id == Event.tenant_id),
                    )
                    .where(Event.id == event_id, Event.tenant_id == tenant_id)
                )
            ).first()
            if row is None:
                raise ApplicationError(
                    "EVENT_NOT_FOUND",
                    "Event was not found in this tenant",
                    status_code=404,
                )
            event_session = EventSession(
                tenant_id=tenant_id,
                event_id=event_id,
                starts_at=starts_at,
                ends_at=ends_at,
                sales_start_at=sales_start_at,
                sales_end_at=sales_end_at,
            )
            session.add(event_session)
            await session.flush()
            session.add(
                _audit(
                    tenant_id,
                    actor_user_id,
                    "SESSION_CREATE",
                    "event_session",
                    event_session.id,
                    client,
                    {"event_id": str(event_id), "starts_at": starts_at.isoformat()},
                )
            )
            event, venue = row
            return _session_record(event_session, event, venue, [])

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
    ) -> TicketTypeRecord:
        async with self._tenant_session(tenant_id) as session:
            row = (
                await session.execute(
                    select(EventSession, Event, Venue)
                    .join(
                        Event,
                        (Event.id == EventSession.event_id)
                        & (Event.tenant_id == EventSession.tenant_id),
                    )
                    .join(
                        Venue,
                        (Venue.id == Event.venue_id) & (Venue.tenant_id == Event.tenant_id),
                    )
                    .where(
                        EventSession.id == session_id,
                        EventSession.tenant_id == tenant_id,
                    )
                )
            ).first()
            if row is None:
                raise ApplicationError(
                    "SESSION_NOT_FOUND",
                    "Session was not found in this tenant",
                    status_code=404,
                )
            ticket_type = TicketType(
                tenant_id=tenant_id,
                session_id=session_id,
                name=name,
                price_minor=price_minor,
                currency=currency,
            )
            session.add(ticket_type)
            try:
                await session.flush()
            except IntegrityError as exc:
                raise ApplicationError(
                    "TICKET_TYPE_EXISTS",
                    "A ticket type with this name already exists for the session",
                    status_code=409,
                ) from exc
            inventory = Inventory(
                tenant_id=tenant_id,
                ticket_type_id=ticket_type.id,
                capacity=capacity,
            )
            session.add(inventory)
            await session.flush()
            session.add(
                _audit(
                    tenant_id,
                    actor_user_id,
                    "TICKET_TYPE_CREATE",
                    "ticket_type",
                    ticket_type.id,
                    client,
                    {"name": name, "capacity": capacity, "price_minor": price_minor},
                )
            )
            return _ticket_record(ticket_type, inventory)

    async def catalog(self, tenant_id: UUID) -> CatalogRecord:
        async with self._tenant_session(tenant_id) as session:
            venues = (
                await session.scalars(
                    select(Venue)
                    .where(Venue.tenant_id == tenant_id)
                    .order_by(Venue.created_at, Venue.id)
                )
            ).all()
            event_rows = (
                await session.execute(
                    select(Event, Venue)
                    .join(
                        Venue,
                        (Venue.id == Event.venue_id) & (Venue.tenant_id == Event.tenant_id),
                    )
                    .where(Event.tenant_id == tenant_id)
                    .order_by(Event.created_at, Event.id)
                )
            ).all()
            session_rows = (
                await session.execute(
                    select(EventSession, Event, Venue)
                    .join(
                        Event,
                        (Event.id == EventSession.event_id)
                        & (Event.tenant_id == EventSession.tenant_id),
                    )
                    .join(
                        Venue,
                        (Venue.id == Event.venue_id) & (Venue.tenant_id == Event.tenant_id),
                    )
                    .where(EventSession.tenant_id == tenant_id)
                    .order_by(EventSession.starts_at, EventSession.id)
                )
            ).all()
            ticket_rows = (
                await session.execute(
                    select(TicketType, Inventory)
                    .join(
                        Inventory,
                        (Inventory.ticket_type_id == TicketType.id)
                        & (Inventory.tenant_id == TicketType.tenant_id),
                    )
                    .where(TicketType.tenant_id == tenant_id)
                    .order_by(TicketType.created_at, TicketType.id)
                )
            ).all()

            tickets_by_session: dict[UUID, list[TicketTypeRecord]] = defaultdict(list)
            for ticket_type, inventory in ticket_rows:
                tickets_by_session[ticket_type.session_id].append(
                    _ticket_record(ticket_type, inventory)
                )

            return CatalogRecord(
                venues=[_venue_record(venue) for venue in venues],
                events=[_event_record(event, venue) for event, venue in event_rows],
                sessions=[
                    _session_record(
                        event_session,
                        event,
                        venue,
                        tickets_by_session[event_session.id],
                    )
                    for event_session, event, venue in session_rows
                ],
            )

    async def create_order(
        self,
        *,
        principal: Principal,
        idempotency_key: str,
        request_hash: str,
        lines: Sequence[OrderLineRequest],
        expires_at: datetime,
        client: RequestContext,
    ) -> CreateOrderResult:
        quantities: dict[UUID, int] = defaultdict(int)
        for line in lines:
            quantities[line.ticket_type_id] += line.quantity
        if not quantities or any(quantity <= 0 for quantity in quantities.values()):
            raise ApplicationError(
                "INVALID_ORDER_LINES",
                "Order must contain at least one positive ticket quantity",
                status_code=422,
            )

        async with self._tenant_session(principal.tenant_id) as session:
            await self._lock_idempotency_scope(
                session,
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                key=idempotency_key,
            )
            existing = await session.scalar(
                select(IdempotencyRecord).where(
                    IdempotencyRecord.tenant_id == principal.tenant_id,
                    IdempotencyRecord.user_id == principal.user_id,
                    IdempotencyRecord.operation == "ORDER_CREATE",
                    IdempotencyRecord.idempotency_key == idempotency_key,
                )
            )
            if existing is not None:
                if existing.request_hash != request_hash:
                    raise ApplicationError(
                        "IDEMPOTENCY_KEY_REUSED",
                        "This Idempotency-Key was already used with different order data",
                        status_code=409,
                    )
                if existing.status != "COMPLETED" or existing.resource_id is None:
                    raise ApplicationError(
                        "IDEMPOTENCY_IN_PROGRESS",
                        "A request with this Idempotency-Key is still processing",
                        status_code=409,
                    )
                return CreateOrderResult(
                    order=await self._order_by_id(
                        session,
                        principal.tenant_id,
                        existing.resource_id,
                    ),
                    replayed=True,
                )

            idempotency = IdempotencyRecord(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                operation="ORDER_CREATE",
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                status="PROCESSING",
                expires_at=max(expires_at, datetime.now(UTC)) + timedelta(days=1),
            )
            session.add(idempotency)
            await session.flush()

            rows = (
                await session.execute(
                    select(Inventory, TicketType, EventSession, Event, Venue)
                    .join(
                        TicketType,
                        (TicketType.id == Inventory.ticket_type_id)
                        & (TicketType.tenant_id == Inventory.tenant_id),
                    )
                    .join(
                        EventSession,
                        (EventSession.id == TicketType.session_id)
                        & (EventSession.tenant_id == TicketType.tenant_id),
                    )
                    .join(
                        Event,
                        (Event.id == EventSession.event_id)
                        & (Event.tenant_id == EventSession.tenant_id),
                    )
                    .join(
                        Venue,
                        (Venue.id == Event.venue_id) & (Venue.tenant_id == Event.tenant_id),
                    )
                    .where(
                        Inventory.tenant_id == principal.tenant_id,
                        Inventory.ticket_type_id.in_(quantities),
                    )
                    .order_by(Inventory.id)
                    .with_for_update(of=Inventory)
                )
            ).all()
            if len(rows) != len(quantities):
                raise ApplicationError(
                    "TICKET_TYPE_NOT_FOUND",
                    "One or more ticket types were not found in this tenant",
                    status_code=404,
                )

            now = datetime.now(UTC)
            currencies = {ticket_type.currency for _, ticket_type, *_ in rows}
            if len(currencies) != 1:
                raise ApplicationError(
                    "MIXED_ORDER_CURRENCY",
                    "A single order cannot mix currencies",
                    status_code=422,
                )

            total_minor = 0
            prepared: list[tuple[Inventory, TicketType, EventSession, int]] = []
            for inventory, ticket_type, event_session, event, _venue in rows:
                quantity = quantities[ticket_type.id]
                if (
                    ticket_type.status != "ACTIVE"
                    or event_session.status != "SCHEDULED"
                    or event.status not in {"PUBLISHED"}
                    or not (event_session.sales_start_at <= now < event_session.sales_end_at)
                ):
                    raise ApplicationError(
                        "TICKET_NOT_ON_SALE",
                        "One or more tickets are not currently on sale",
                        status_code=409,
                    )
                available = inventory.capacity - inventory.reserved_qty - inventory.sold_qty
                if available < quantity:
                    record_inventory_conflict()
                    raise ApplicationError(
                        "INVENTORY_INSUFFICIENT",
                        "Insufficient inventory for one or more tickets",
                        status_code=409,
                        details={
                            "ticket_type_id": str(ticket_type.id),
                            "requested": quantity,
                            "available": available,
                        },
                    )
                prepared.append((inventory, ticket_type, event_session, quantity))
                total_minor += ticket_type.price_minor * quantity

            order = Order(
                tenant_id=principal.tenant_id,
                organization_id=principal.organization_id,
                user_id=principal.user_id,
                order_no=_new_order_no(),
                status=OrderStatus.PENDING_PAYMENT.value,
                currency=next(iter(currencies)),
                total_minor=total_minor,
                expires_at=expires_at,
            )
            session.add(order)
            await session.flush()

            item_records: list[OrderItem] = []
            for _inventory, ticket_type, event_session, quantity in prepared:
                item = OrderItem(
                    tenant_id=principal.tenant_id,
                    order_id=order.id,
                    session_id=event_session.id,
                    ticket_type_id=ticket_type.id,
                    ticket_name=ticket_type.name,
                    session_starts_at=event_session.starts_at,
                    quantity=quantity,
                    unit_price_minor=ticket_type.price_minor,
                    subtotal_minor=ticket_type.price_minor * quantity,
                )
                session.add(item)
                item_records.append(item)
            await session.flush()

            for (inventory, _ticket_type, _event_session, quantity), item in zip(
                prepared,
                item_records,
                strict=True,
            ):
                inventory.reserved_qty += quantity
                inventory.version += 1
                session.add(
                    InventoryMovement(
                        tenant_id=principal.tenant_id,
                        inventory_id=inventory.id,
                        order_item_id=item.id,
                        movement_type=InventoryMovementType.RESERVE.value,
                        quantity=quantity,
                    )
                )
            await session.flush()

            result_record = _order_record(order, item_records)
            idempotency.status = "COMPLETED"
            idempotency.resource_id = order.id
            idempotency.response_status = 201
            idempotency.response_body = _order_json(result_record)
            session.add(
                _audit(
                    principal.tenant_id,
                    principal.user_id,
                    "ORDER_CREATE",
                    "order",
                    order.id,
                    client,
                    {
                        "order_no": order.order_no,
                        "total_minor": order.total_minor,
                        "idempotency_key": idempotency_key,
                    },
                )
            )
            session.add(
                _outbox(
                    principal.tenant_id,
                    "ORDER_CREATED",
                    "order",
                    order.id,
                    {"order_id": str(order.id), "order_no": order.order_no},
                    client,
                )
            )
            return CreateOrderResult(order=result_record, replayed=False)

    async def list_orders(
        self,
        *,
        tenant_id: UUID,
        limit: int,
        offset: int,
    ) -> OrderPage:
        async with self._tenant_session(tenant_id) as session:
            total = await session.scalar(
                select(func.count()).select_from(Order).where(Order.tenant_id == tenant_id)
            )
            orders = (
                await session.scalars(
                    select(Order)
                    .where(Order.tenant_id == tenant_id)
                    .order_by(Order.created_at.desc(), Order.id.desc())
                    .limit(limit)
                    .offset(offset)
                )
            ).all()
            return OrderPage(
                items=await self._hydrate_orders(session, tenant_id, orders),
                total=total or 0,
            )

    async def get_order(self, *, tenant_id: UUID, order_id: UUID) -> OrderRecord:
        async with self._tenant_session(tenant_id) as session:
            return await self._order_by_id(session, tenant_id, order_id)

    async def cancel_order(
        self,
        *,
        principal: Principal,
        order_id: UUID,
        client: RequestContext,
    ) -> OrderRecord:
        async with self._tenant_session(principal.tenant_id) as session:
            order = await session.scalar(
                select(Order)
                .where(
                    Order.id == order_id,
                    Order.tenant_id == principal.tenant_id,
                )
                .with_for_update()
            )
            if order is None:
                raise ApplicationError(
                    "ORDER_NOT_FOUND",
                    "Order was not found in this tenant",
                    status_code=404,
                )
            if order.status == OrderStatus.CANCELLED.value:
                return await self._order_by_id(session, principal.tenant_id, order_id)
            if order.status != OrderStatus.PENDING_PAYMENT.value:
                raise ApplicationError(
                    "ORDER_CANNOT_CANCEL",
                    "Only pending-payment orders can be cancelled",
                    status_code=409,
                )
            ensure_transition(
                OrderStatus(order.status),
                OrderStatus.CANCELLED,
            )

            item_rows = (
                await session.execute(
                    select(OrderItem, Inventory, TicketType)
                    .join(
                        TicketType,
                        (TicketType.id == OrderItem.ticket_type_id)
                        & (TicketType.tenant_id == OrderItem.tenant_id),
                    )
                    .join(
                        Inventory,
                        (Inventory.ticket_type_id == TicketType.id)
                        & (Inventory.tenant_id == TicketType.tenant_id),
                    )
                    .where(
                        OrderItem.order_id == order.id,
                        OrderItem.tenant_id == principal.tenant_id,
                    )
                    .order_by(Inventory.id)
                    .with_for_update(of=Inventory)
                )
            ).all()
            for order_item, inventory, _ticket_type in item_rows:
                if inventory.reserved_qty < order_item.quantity:
                    raise RuntimeError("Inventory reservation invariant violated")
                inventory.reserved_qty -= order_item.quantity
                inventory.version += 1
                session.add(
                    InventoryMovement(
                        tenant_id=principal.tenant_id,
                        inventory_id=inventory.id,
                        order_item_id=order_item.id,
                        movement_type=InventoryMovementType.RELEASE.value,
                        quantity=order_item.quantity,
                    )
                )
            order.status = OrderStatus.CANCELLED.value
            order.version += 1
            session.add(
                _audit(
                    principal.tenant_id,
                    principal.user_id,
                    "ORDER_CANCEL",
                    "order",
                    order.id,
                    client,
                    {"order_no": order.order_no},
                )
            )
            session.add(
                _outbox(
                    principal.tenant_id,
                    "ORDER_CANCELLED",
                    "order",
                    order.id,
                    {
                        "order_id": str(order.id),
                        "order_no": order.order_no,
                        "reason": "USER_CANCELLED",
                    },
                    client,
                )
            )
            await session.flush()
            return await self._order_by_id(session, principal.tenant_id, order.id)

    async def expire_pending_orders(self, *, tenant_id: UUID, limit: int = 100) -> int:
        expired_count = 0
        async with self._tenant_session(tenant_id) as session:
            orders = (
                await session.scalars(
                    select(Order)
                    .where(
                        Order.tenant_id == tenant_id,
                        Order.status == OrderStatus.PENDING_PAYMENT.value,
                        Order.expires_at <= datetime.now(UTC),
                    )
                    .order_by(Order.expires_at, Order.id)
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
            ).all()
            for order in orders:
                item_rows = (
                    await session.execute(
                        select(OrderItem, Inventory, TicketType)
                        .join(
                            TicketType,
                            (TicketType.id == OrderItem.ticket_type_id)
                            & (TicketType.tenant_id == OrderItem.tenant_id),
                        )
                        .join(
                            Inventory,
                            (Inventory.ticket_type_id == TicketType.id)
                            & (Inventory.tenant_id == TicketType.tenant_id),
                        )
                        .where(
                            OrderItem.tenant_id == tenant_id,
                            OrderItem.order_id == order.id,
                        )
                        .order_by(Inventory.id)
                        .with_for_update(of=Inventory)
                    )
                ).all()
                for order_item, inventory, _ticket_type in item_rows:
                    if inventory.reserved_qty < order_item.quantity:
                        raise RuntimeError("Inventory reservation invariant violated")
                    inventory.reserved_qty -= order_item.quantity
                    inventory.version += 1
                    session.add(
                        InventoryMovement(
                            tenant_id=tenant_id,
                            inventory_id=inventory.id,
                            order_item_id=order_item.id,
                            movement_type=InventoryMovementType.RELEASE.value,
                            quantity=order_item.quantity,
                        )
                    )
                ensure_transition(
                    OrderStatus(order.status),
                    OrderStatus.CANCELLED,
                )
                order.status = OrderStatus.CANCELLED.value
                order.version += 1
                session.add(
                    _audit(
                        tenant_id,
                        None,
                        "ORDER_EXPIRE",
                        "order",
                        order.id,
                        RequestContext(
                            ip_address=None,
                            user_agent="celery:expire-orders",
                            request_id=None,
                            trace_id=None,
                        ),
                        {"order_no": order.order_no, "reason": "PAYMENT_TIMEOUT"},
                    )
                )
                session.add(
                    _outbox(
                        tenant_id,
                        "ORDER_CANCELLED",
                        "order",
                        order.id,
                        {
                            "order_id": str(order.id),
                            "order_no": order.order_no,
                            "reason": "PAYMENT_TIMEOUT",
                        },
                        RequestContext(None, "celery:expire-orders", None, None),
                    )
                )
                expired_count += 1
        return expired_count

    async def expire_all_tenants(self, *, limit_per_tenant: int = 100) -> int:
        async with self._sessions() as session:
            tenant_ids = (await session.scalars(select(Tenant.id))).all()
        expired = 0
        for tenant_id in tenant_ids:
            expired += await self.expire_pending_orders(
                tenant_id=tenant_id,
                limit=limit_per_tenant,
            )
        return expired

    async def _lock_idempotency_scope(
        self,
        session: AsyncSession,
        *,
        tenant_id: UUID,
        user_id: UUID,
        key: str,
    ) -> None:
        material = f"ORDER_CREATE:{tenant_id}:{user_id}:{key}".encode()
        lock_key = int.from_bytes(
            hashlib.sha256(material).digest()[:8],
            byteorder="big",
            signed=True,
        )
        await session.execute(select(func.pg_advisory_xact_lock(lock_key)))

    async def _hydrate_orders(
        self,
        session: AsyncSession,
        tenant_id: UUID,
        orders: Sequence[Order],
    ) -> list[OrderRecord]:
        if not orders:
            return []
        items = (
            await session.scalars(
                select(OrderItem)
                .where(
                    OrderItem.tenant_id == tenant_id,
                    OrderItem.order_id.in_([order.id for order in orders]),
                )
                .order_by(OrderItem.created_at, OrderItem.id)
            )
        ).all()
        by_order: dict[UUID, list[OrderItem]] = defaultdict(list)
        for item in items:
            by_order[item.order_id].append(item)
        return [_order_record(order, by_order[order.id]) for order in orders]

    async def _order_by_id(
        self,
        session: AsyncSession,
        tenant_id: UUID,
        order_id: UUID,
    ) -> OrderRecord:
        order = await session.scalar(
            select(Order).where(Order.id == order_id, Order.tenant_id == tenant_id)
        )
        if order is None:
            raise ApplicationError(
                "ORDER_NOT_FOUND",
                "Order was not found in this tenant",
                status_code=404,
            )
        records = await self._hydrate_orders(session, tenant_id, [order])
        return records[0]


def _new_order_no() -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    return f"HL-{stamp}-{secrets.token_hex(6).upper()}"


def _venue_record(venue: Venue) -> VenueRecord:
    return VenueRecord(
        id=venue.id,
        organization_id=venue.organization_id,
        name=venue.name,
        timezone=venue.timezone,
        capacity=venue.capacity,
        created_at=venue.created_at,
    )


def _event_record(event: Event, venue: Venue) -> EventRecord:
    return EventRecord(
        id=event.id,
        organization_id=event.organization_id,
        venue_id=venue.id,
        venue_name=venue.name,
        title=event.title,
        slug=event.slug,
        description=event.description,
        status=event.status,
        created_at=event.created_at,
    )


def _ticket_record(ticket_type: TicketType, inventory: Inventory) -> TicketTypeRecord:
    return TicketTypeRecord(
        id=ticket_type.id,
        session_id=ticket_type.session_id,
        name=ticket_type.name,
        price_minor=ticket_type.price_minor,
        currency=ticket_type.currency,
        status=ticket_type.status,
        capacity=inventory.capacity,
        reserved_qty=inventory.reserved_qty,
        sold_qty=inventory.sold_qty,
    )


def _session_record(
    event_session: EventSession,
    event: Event,
    venue: Venue,
    tickets: Sequence[TicketTypeRecord],
) -> SessionRecord:
    return SessionRecord(
        id=event_session.id,
        event_id=event.id,
        event_title=event.title,
        venue_name=venue.name,
        starts_at=event_session.starts_at,
        ends_at=event_session.ends_at,
        sales_start_at=event_session.sales_start_at,
        sales_end_at=event_session.sales_end_at,
        status=event_session.status,
        ticket_types=tickets,
    )


def _order_record(order: Order, items: Sequence[OrderItem]) -> OrderRecord:
    return OrderRecord(
        id=order.id,
        order_no=order.order_no,
        status=OrderStatus(order.status),
        currency=order.currency,
        total_minor=order.total_minor,
        expires_at=order.expires_at,
        created_at=order.created_at,
        items=[
            OrderItemRecord(
                ticket_type_id=item.ticket_type_id,
                session_id=item.session_id,
                ticket_name=item.ticket_name,
                session_starts_at=item.session_starts_at,
                quantity=item.quantity,
                unit_price_minor=item.unit_price_minor,
                subtotal_minor=item.subtotal_minor,
            )
            for item in items
        ],
    )


def _order_json(order: OrderRecord) -> dict:
    return {
        "id": str(order.id),
        "order_no": order.order_no,
        "status": order.status.value,
        "currency": order.currency,
        "total_minor": order.total_minor,
        "expires_at": order.expires_at.isoformat(),
        "created_at": order.created_at.isoformat(),
        "items": [
            {
                "ticket_type_id": str(item.ticket_type_id),
                "session_id": str(item.session_id),
                "ticket_name": item.ticket_name,
                "session_starts_at": item.session_starts_at.isoformat(),
                "quantity": item.quantity,
                "unit_price_minor": item.unit_price_minor,
                "subtotal_minor": item.subtotal_minor,
            }
            for item in order.items
        ],
    }


def _audit(
    tenant_id: UUID,
    actor_user_id: UUID | None,
    action: str,
    resource_type: str,
    resource_id: UUID,
    client: RequestContext,
    details: dict,
) -> AuditLog:
    return AuditLog(
        id=uuid4(),
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome="SUCCESS",
        request_id=client.request_id,
        trace_id=client.trace_id,
        ip_address=client.ip_address,
        user_agent=client.user_agent,
        details=details,
    )


def _outbox(
    tenant_id: UUID,
    event_type: str,
    aggregate_type: str,
    aggregate_id: UUID,
    payload: dict,
    client: RequestContext,
) -> OutboxEvent:
    return OutboxEvent(
        id=uuid4(),
        tenant_id=tenant_id,
        event_type=event_type,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        payload=payload,
        trace_id=client.trace_id,
        request_id=client.request_id,
        status="PENDING",
    )
