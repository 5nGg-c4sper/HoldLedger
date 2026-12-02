import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from holdledger.application.errors import ApplicationError
from holdledger.application.identity import RequestContext
from holdledger.application.ticketing import TicketingService
from holdledger.domain.identity import ROLE_PERMISSIONS, MembershipRole, Principal
from holdledger.domain.ticketing import OrderLineRequest
from holdledger.infrastructure.db.models import (
    Event,
    EventSession,
    IdempotencyRecord,
    Inventory,
    Membership,
    Order,
    OrderItem,
    Organization,
    OutboxEvent,
    ProcessedMessage,
    Tenant,
    TicketType,
    User,
    Venue,
)
from holdledger.infrastructure.db.ticketing_store import SqlTicketingStore

TEST_DATABASE_URL = os.getenv("HOLDLEDGER_TEST_DATABASE_URL")


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.skipif(not TEST_DATABASE_URL, reason="HOLDLEDGER_TEST_DATABASE_URL is not set")
async def test_concurrent_orders_never_oversell() -> None:
    engine = create_async_engine(
        str(TEST_DATABASE_URL),
        pool_size=20,
        max_overflow=20,
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    suffix = uuid4().hex[:10]
    venue_id = uuid4()
    event_id = uuid4()
    session_id = uuid4()
    ticket_id = uuid4()
    duplicate_ticket_id = uuid4()
    order_expiry = datetime.now(UTC) + timedelta(minutes=15)
    client = RequestContext(
        ip_address="127.0.0.1",
        user_agent="pytest-concurrency",
        request_id=f"request-{suffix}",
        trace_id="1" * 32,
    )

    try:
        async with sessions() as db:
            async with db.begin():
                tenant = await db.scalar(select(Tenant).where(Tenant.slug == "demo"))
                assert tenant is not None
                await db.execute(
                    text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
                    {"tenant_id": str(tenant.id)},
                )
                row = (
                    await db.execute(
                        select(User, Membership, Organization)
                        .join(Membership, Membership.user_id == User.id)
                        .join(
                            Organization,
                            (Organization.id == Membership.organization_id)
                            & (Organization.tenant_id == Membership.tenant_id),
                        )
                        .where(
                            Membership.tenant_id == tenant.id,
                            Membership.status == "ACTIVE",
                            Membership.role == "TENANT_ADMIN",
                        )
                    )
                ).first()
                assert row is not None
                user, membership, organization = row
                membership_role = MembershipRole(membership.role)
                principal = Principal(
                    user_id=user.id,
                    email=user.email,
                    display_name=user.display_name,
                    tenant_id=tenant.id,
                    tenant_slug=tenant.slug,
                    tenant_name=tenant.name,
                    membership_id=membership.id,
                    organization_id=organization.id,
                    organization_name=organization.name,
                    role=membership_role,
                    membership_version=membership.version,
                    permissions=ROLE_PERMISSIONS[membership_role],
                )

                db.add(
                    Venue(
                        id=venue_id,
                        tenant_id=tenant.id,
                        organization_id=organization.id,
                        name=f"Concurrency Hall {suffix}",
                        timezone="UTC",
                        capacity=100,
                    )
                )
                await db.flush()
                db.add(
                    Event(
                        id=event_id,
                        tenant_id=tenant.id,
                        organization_id=organization.id,
                        venue_id=venue_id,
                        title=f"Concurrency Event {suffix}",
                        slug=f"concurrency-{suffix}",
                        status="PUBLISHED",
                    )
                )
                starts_at = datetime.now(UTC) + timedelta(days=10)
                db.add(
                    EventSession(
                        id=session_id,
                        tenant_id=tenant.id,
                        event_id=event_id,
                        starts_at=starts_at,
                        ends_at=starts_at + timedelta(hours=2),
                        sales_start_at=datetime.now(UTC) - timedelta(days=1),
                        sales_end_at=starts_at - timedelta(hours=1),
                        status="SCHEDULED",
                    )
                )
                await db.flush()
                db.add_all(
                    [
                        TicketType(
                            id=ticket_id,
                            tenant_id=tenant.id,
                            session_id=session_id,
                            name="Limited",
                            price_minor=10_000,
                            currency="CNY",
                        ),
                        TicketType(
                            id=duplicate_ticket_id,
                            tenant_id=tenant.id,
                            session_id=session_id,
                            name="Duplicate Check",
                            price_minor=5_000,
                            currency="CNY",
                        ),
                    ]
                )
                await db.flush()
                db.add_all(
                    [
                        Inventory(
                            tenant_id=tenant.id,
                            ticket_type_id=ticket_id,
                            capacity=12,
                        ),
                        Inventory(
                            tenant_id=tenant.id,
                            ticket_type_id=duplicate_ticket_id,
                            capacity=5,
                        ),
                    ]
                )

        service = TicketingService(store=SqlTicketingStore(engine))
        requests = [
            service.create_order(
                principal=principal,
                idempotency_key=f"oversell-{suffix}-{index:02d}",
                lines=[OrderLineRequest(ticket_type_id=ticket_id, quantity=1)],
                expires_at=order_expiry,
                client=client,
            )
            for index in range(24)
        ]
        results = await asyncio.gather(*requests, return_exceptions=True)
        successful = [result for result in results if not isinstance(result, Exception)]
        conflicts = [
            result
            for result in results
            if isinstance(result, ApplicationError) and result.code == "INVENTORY_INSUFFICIENT"
        ]

        assert len(successful) == 12
        assert len(conflicts) == 12

        async with sessions() as db:
            async with db.begin():
                await db.execute(
                    text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
                    {"tenant_id": str(principal.tenant_id)},
                )
                inventory = await db.scalar(
                    select(Inventory).where(
                        Inventory.tenant_id == principal.tenant_id,
                        Inventory.ticket_type_id == ticket_id,
                    )
                )
                assert inventory is not None
                assert inventory.reserved_qty == 12
                assert inventory.sold_qty == 0
                assert inventory.reserved_qty + inventory.sold_qty <= inventory.capacity

        duplicate_key = f"duplicate-{suffix}"
        duplicate_results = await asyncio.gather(
            service.create_order(
                principal=principal,
                idempotency_key=duplicate_key,
                lines=[OrderLineRequest(ticket_type_id=duplicate_ticket_id, quantity=1)],
                expires_at=order_expiry,
                client=client,
            ),
            service.create_order(
                principal=principal,
                idempotency_key=duplicate_key,
                lines=[OrderLineRequest(ticket_type_id=duplicate_ticket_id, quantity=1)],
                expires_at=order_expiry,
                client=client,
            ),
        )
        assert duplicate_results[0].order.id == duplicate_results[1].order.id
        assert sorted(result.replayed for result in duplicate_results) == [False, True]

        async with sessions() as db:
            async with db.begin():
                await db.execute(
                    text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
                    {"tenant_id": str(principal.tenant_id)},
                )
                duplicate_inventory = await db.scalar(
                    select(Inventory).where(
                        Inventory.tenant_id == principal.tenant_id,
                        Inventory.ticket_type_id == duplicate_ticket_id,
                    )
                )
                assert duplicate_inventory is not None
                assert duplicate_inventory.reserved_qty == 1
    finally:
        async with sessions() as db:
            async with db.begin():
                tenant = await db.scalar(select(Tenant).where(Tenant.slug == "demo"))
                if tenant is not None:
                    await db.execute(
                        text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
                        {"tenant_id": str(tenant.id)},
                    )
                    await db.execute(
                        delete(IdempotencyRecord).where(
                            IdempotencyRecord.tenant_id == tenant.id,
                            IdempotencyRecord.idempotency_key.like(f"%{suffix}%"),
                        )
                    )
                    order_ids = (
                        await db.scalars(
                            select(OrderItem.order_id).where(
                                OrderItem.tenant_id == tenant.id,
                                OrderItem.ticket_type_id.in_([ticket_id, duplicate_ticket_id]),
                            )
                        )
                    ).all()
                    event_ids = (
                        await db.scalars(
                            select(OutboxEvent.id).where(
                                OutboxEvent.tenant_id == tenant.id,
                                OutboxEvent.aggregate_id.in_(order_ids),
                            )
                        )
                    ).all()
                    if event_ids:
                        await db.execute(
                            delete(ProcessedMessage).where(
                                ProcessedMessage.message_id.in_(
                                    [str(event_id) for event_id in event_ids]
                                )
                            )
                        )
                    await db.execute(
                        delete(OutboxEvent).where(
                            OutboxEvent.tenant_id == tenant.id,
                            OutboxEvent.aggregate_id.in_(order_ids),
                        )
                    )
                    await db.execute(
                        delete(Order).where(
                            Order.tenant_id == tenant.id,
                            Order.id.in_(order_ids),
                        )
                    )
                    await db.execute(
                        delete(Inventory).where(
                            Inventory.ticket_type_id.in_([ticket_id, duplicate_ticket_id])
                        )
                    )
                    await db.execute(
                        delete(TicketType).where(
                            TicketType.id.in_([ticket_id, duplicate_ticket_id])
                        )
                    )
                    await db.execute(delete(EventSession).where(EventSession.id == session_id))
                    await db.execute(delete(Event).where(Event.id == event_id))
                    await db.execute(delete(Venue).where(Venue.id == venue_id))
        await engine.dispose()
