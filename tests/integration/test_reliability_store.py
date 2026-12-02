import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from holdledger.application.identity import RequestContext
from holdledger.application.payments import PaymentService
from holdledger.application.reliability import ConsumerStatus, OutboxMessage, ReliabilityService
from holdledger.application.ticketing import TicketingService
from holdledger.config import Settings
from holdledger.domain.identity import ROLE_PERMISSIONS, MembershipRole, Principal
from holdledger.domain.ticketing import OrderLineRequest
from holdledger.infrastructure.db.models import (
    Event,
    EventSession,
    IdempotencyRecord,
    Inventory,
    Membership,
    Notification,
    Order,
    Organization,
    OutboxEvent,
    Payment,
    PaymentWebhookEvent,
    ProcessedMessage,
    Refund,
    Tenant,
    TicketType,
    User,
    Venue,
)
from holdledger.infrastructure.db.payment_store import SqlPaymentStore
from holdledger.infrastructure.db.reliability_store import SqlReliabilityStore
from holdledger.infrastructure.db.ticketing_store import SqlTicketingStore

TEST_DATABASE_URL = os.getenv("HOLDLEDGER_TEST_DATABASE_URL")


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.skipif(not TEST_DATABASE_URL, reason="HOLDLEDGER_TEST_DATABASE_URL is not set")
async def test_outbox_refund_and_consumer_idempotency() -> None:
    engine = create_async_engine(str(TEST_DATABASE_URL), pool_size=10, max_overflow=10)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    suffix = uuid4().hex[:10]
    venue_id, event_id, session_id, ticket_id = uuid4(), uuid4(), uuid4(), uuid4()
    client = RequestContext("127.0.0.1", "pytest-reliability", "reliability-test", "3" * 32)
    settings = Settings(_env_file=None, HOLDLEDGER_ENV="test")
    order_uuid = None
    refund_uuid = None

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
                            Membership.role == "TENANT_ADMIN",
                        )
                    )
                ).first()
                assert row is not None
                user, membership, organization = row
                role = MembershipRole(membership.role)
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
                    role=role,
                    membership_version=membership.version,
                    permissions=ROLE_PERMISSIONS[role],
                )
                db.add(
                    Venue(
                        id=venue_id,
                        tenant_id=tenant.id,
                        organization_id=organization.id,
                        name=f"Reliability Hall {suffix}",
                        timezone="UTC",
                        capacity=30,
                    )
                )
                await db.flush()
                starts_at = datetime.now(UTC) + timedelta(days=8)
                db.add(
                    Event(
                        id=event_id,
                        tenant_id=tenant.id,
                        organization_id=organization.id,
                        venue_id=venue_id,
                        title=f"Reliability Event {suffix}",
                        slug=f"reliability-{suffix}",
                        status="PUBLISHED",
                    )
                )
                await db.flush()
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
                db.add(
                    TicketType(
                        id=ticket_id,
                        tenant_id=tenant.id,
                        session_id=session_id,
                        name="Reliability Ticket",
                        price_minor=9_900,
                        currency="CNY",
                    )
                )
                await db.flush()
                db.add(
                    Inventory(
                        tenant_id=tenant.id,
                        ticket_type_id=ticket_id,
                        capacity=3,
                    )
                )

        ticketing = TicketingService(store=SqlTicketingStore(engine))
        payments = PaymentService(
            store=SqlPaymentStore(engine, provider=settings.payment_provider),
            settings=settings,
        )
        reliability = ReliabilityService(store=SqlReliabilityStore(engine))
        order = await ticketing.create_order(
            principal=principal,
            idempotency_key=f"reliability-order-{suffix}",
            lines=[OrderLineRequest(ticket_type_id=ticket_id, quantity=1)],
            expires_at=datetime.now(UTC) + timedelta(minutes=15),
            client=client,
        )
        order_uuid = order.order.id
        payment = await payments.simulate_payment(
            principal=principal,
            order_id=order.order.id,
            client=client,
        )
        assert payment.callback.status.value == "PROCESSED"

        refund_key = f"reliability-refund-{suffix}"
        refund = await reliability.request_refund(
            principal=principal,
            order_id=order.order.id,
            reason="Schedule conflict",
            idempotency_key=refund_key,
            client=client,
        )
        repeated = await reliability.request_refund(
            principal=principal,
            order_id=order.order.id,
            reason="Schedule conflict",
            idempotency_key=refund_key,
            client=client,
        )
        assert repeated.id == refund.id
        refund_uuid = refund.id

        async with sessions() as db:
            async with db.begin():
                await db.execute(
                    text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
                    {"tenant_id": str(principal.tenant_id)},
                )
                notification_event = await db.scalar(
                    select(OutboxEvent)
                    .where(
                        OutboxEvent.tenant_id == principal.tenant_id,
                        OutboxEvent.aggregate_id == order.order.id,
                        OutboxEvent.event_type == "ORDER_CREATED",
                    )
                    .order_by(OutboxEvent.created_at)
                )
                refund_event = await db.scalar(
                    select(OutboxEvent)
                    .where(
                        OutboxEvent.tenant_id == principal.tenant_id,
                        OutboxEvent.aggregate_id == refund.id,
                        OutboxEvent.event_type == "REFUND_REQUESTED",
                    )
                    .order_by(OutboxEvent.created_at)
                )
                assert notification_event is not None
                assert refund_event is not None
                notification_id = notification_event.id
                notification_message = OutboxMessage(
                    id=notification_event.id,
                    tenant_id=principal.tenant_id,
                    event_type=notification_event.event_type,
                    payload=notification_event.payload,
                    trace_id=notification_event.trace_id,
                    request_id=notification_event.request_id,
                    attempts=notification_event.attempts,
                )
                refund_message = OutboxMessage(
                    id=refund_event.id,
                    tenant_id=principal.tenant_id,
                    event_type=refund_event.event_type,
                    payload=refund_event.payload,
                    trace_id=refund_event.trace_id,
                    request_id=refund_event.request_id,
                    attempts=refund_event.attempts,
                )
        first_notification = await reliability.consume_notification(notification_message)
        second_notification = await reliability.consume_notification(notification_message)
        assert first_notification.status in {
            ConsumerStatus.PROCESSED,
            ConsumerStatus.DUPLICATE,
        }
        assert second_notification.status == ConsumerStatus.DUPLICATE
        stale_notification = await reliability.consume_notification(
            OutboxMessage(
                id=uuid4(),
                tenant_id=principal.tenant_id,
                event_type="ORDER_CREATED",
                payload={"order_id": str(order.order.id)},
                trace_id=None,
                request_id=None,
                attempts=1,
            )
        )
        assert stale_notification.status == ConsumerStatus.IGNORED

        first_refund = await reliability.consume_refund(refund_message)
        second_refund = await reliability.consume_refund(refund_message)
        assert first_refund.status in {ConsumerStatus.PROCESSED, ConsumerStatus.DUPLICATE}
        assert second_refund.status == ConsumerStatus.DUPLICATE

        async with sessions() as db:
            async with db.begin():
                await db.execute(
                    text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
                    {"tenant_id": str(principal.tenant_id)},
                )
                final_order = await db.scalar(select(Order).where(Order.id == order.order.id))
                final_refund = await db.scalar(select(Refund).where(Refund.id == refund.id))
                assert final_order is not None and final_order.status == "REFUNDED"
                assert final_refund is not None and final_refund.status == "SUCCEEDED"

                notification_count = await db.scalar(
                    select(func.count())
                    .select_from(Notification)
                    .where(
                        Notification.order_id == order.order.id,
                        Notification.kind == "ORDER_CREATED",
                    )
                )
                assert notification_count == 1
                processed_count = await db.scalar(
                    select(func.count())
                    .select_from(ProcessedMessage)
                    .where(ProcessedMessage.message_id == str(notification_id))
                )
                assert processed_count == 1

                events = (
                    await db.scalars(
                        select(OutboxEvent).where(
                            OutboxEvent.tenant_id == principal.tenant_id,
                            OutboxEvent.aggregate_id.in_([order.order.id, refund.id]),
                        )
                    )
                ).all()
                event_types = {event.event_type for event in events}
                assert {"ORDER_CREATED", "ORDER_PAID", "REFUND_REQUESTED"} <= event_types
                assert "REFUND_COMPLETED" in event_types
    finally:
        async with sessions() as db:
            async with db.begin():
                tenant = await db.scalar(select(Tenant).where(Tenant.slug == "demo"))
                if tenant is not None:
                    await db.execute(
                        text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
                        {"tenant_id": str(tenant.id)},
                    )
                    order_ids = [order_uuid] if order_uuid is not None else []
                    aggregate_ids = list(order_ids)
                    if refund_uuid is not None:
                        aggregate_ids.append(refund_uuid)
                    if order_ids:
                        outbox_ids = (
                            await db.scalars(
                                select(OutboxEvent.id).where(
                                    OutboxEvent.aggregate_id.in_(aggregate_ids)
                                )
                            )
                        ).all()
                        processed_ids = [str(event_id) for event_id in outbox_ids]
                        await db.execute(
                            delete(ProcessedMessage).where(
                                ProcessedMessage.message_id.in_(processed_ids)
                            )
                        )
                        await db.execute(
                            delete(Notification).where(Notification.order_id.in_(order_ids))
                        )
                        await db.execute(delete(Refund).where(Refund.order_id.in_(order_ids)))
                        await db.execute(
                            delete(PaymentWebhookEvent).where(
                                PaymentWebhookEvent.order_id.in_(order_ids)
                            )
                        )
                        await db.execute(delete(Payment).where(Payment.order_id.in_(order_ids)))
                        await db.execute(
                            delete(OutboxEvent).where(OutboxEvent.aggregate_id.in_(aggregate_ids))
                        )
                        await db.execute(delete(Order).where(Order.id.in_(order_ids)))
                    await db.execute(
                        delete(IdempotencyRecord).where(
                            IdempotencyRecord.idempotency_key.like(f"%{suffix}%")
                        )
                    )
                    await db.execute(delete(Inventory).where(Inventory.ticket_type_id == ticket_id))
                    await db.execute(delete(TicketType).where(TicketType.id == ticket_id))
                    await db.execute(delete(EventSession).where(EventSession.id == session_id))
                    await db.execute(delete(Event).where(Event.id == event_id))
                    await db.execute(delete(Venue).where(Venue.id == venue_id))
        await engine.dispose()
