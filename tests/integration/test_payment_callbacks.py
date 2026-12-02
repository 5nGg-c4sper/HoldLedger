import hashlib
import hmac
import json
import os
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from holdledger.application.identity import RequestContext
from holdledger.application.payments import CallbackStatus, PaymentService
from holdledger.application.ticketing import TicketingService
from holdledger.config import Settings
from holdledger.domain.identity import ROLE_PERMISSIONS, MembershipRole, Principal
from holdledger.domain.ticketing import OrderLineRequest, OrderStatus
from holdledger.infrastructure.db.models import (
    Event,
    EventSession,
    IdempotencyRecord,
    Inventory,
    Membership,
    Order,
    Organization,
    OutboxEvent,
    Payment,
    PaymentWebhookEvent,
    ProcessedMessage,
    Tenant,
    TicketType,
    User,
    Venue,
)
from holdledger.infrastructure.db.payment_store import SqlPaymentStore
from holdledger.infrastructure.db.ticketing_store import SqlTicketingStore

TEST_DATABASE_URL = os.getenv("HOLDLEDGER_TEST_DATABASE_URL")


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.skipif(not TEST_DATABASE_URL, reason="HOLDLEDGER_TEST_DATABASE_URL is not set")
async def test_payment_duplicate_late_callback_and_timeout_release() -> None:
    engine = create_async_engine(str(TEST_DATABASE_URL), pool_size=10, max_overflow=10)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    suffix = uuid4().hex[:10]
    venue_id, event_id, session_id, ticket_id = uuid4(), uuid4(), uuid4(), uuid4()
    client = RequestContext("127.0.0.1", "pytest-payment", "payment-test", "2" * 32)
    settings = Settings(_env_file=None, HOLDLEDGER_ENV="test")
    order_ids = []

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
                        name=f"Payment Hall {suffix}",
                        timezone="UTC",
                        capacity=50,
                    )
                )
                await db.flush()
                starts_at = datetime.now(UTC) + timedelta(days=5)
                db.add(
                    Event(
                        id=event_id,
                        tenant_id=tenant.id,
                        organization_id=organization.id,
                        venue_id=venue_id,
                        title=f"Payment Event {suffix}",
                        slug=f"payment-{suffix}",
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
                        name="Payment Ticket",
                        price_minor=8_800,
                        currency="CNY",
                    )
                )
                await db.flush()
                db.add(
                    Inventory(
                        tenant_id=tenant.id,
                        ticket_type_id=ticket_id,
                        capacity=2,
                    )
                )

        ticketing = TicketingService(store=SqlTicketingStore(engine))
        payment_store = SqlPaymentStore(engine, provider=settings.payment_provider)
        payments = PaymentService(store=payment_store, settings=settings)

        first_order = await ticketing.create_order(
            principal=principal,
            idempotency_key=f"payment-paid-{suffix}",
            lines=[OrderLineRequest(ticket_type_id=ticket_id, quantity=1)],
            expires_at=datetime.now(UTC) + timedelta(minutes=15),
            client=client,
        )
        order_ids.append(first_order.order.id)
        simulation = await payments.simulate_payment(
            principal=principal,
            order_id=first_order.order.id,
            client=client,
        )
        assert simulation.callback.status == CallbackStatus.PROCESSED

        duplicate = await payments.process_callback(
            raw_body=simulation.callback_body.encode(),
            signature=simulation.signature,
            timestamp=simulation.timestamp,
            client=client,
        )
        assert duplicate.status == CallbackStatus.DUPLICATE

        expired_order = await ticketing.create_order(
            principal=principal,
            idempotency_key=f"payment-expired-{suffix}",
            lines=[OrderLineRequest(ticket_type_id=ticket_id, quantity=1)],
            expires_at=datetime.now(UTC) - timedelta(minutes=1),
            client=client,
        )
        order_ids.append(expired_order.order.id)
        expired_seed = await payment_store.prepare_simulated_payment(
            tenant_id=principal.tenant_id,
            order_id=expired_order.order.id,
        )
        expired_count = await ticketing.expire_pending_orders(
            tenant_id=principal.tenant_id,
        )
        assert expired_count >= 1

        timestamp = str(int(time.time()))
        payload = {
            "provider": settings.payment_provider,
            "event_id": expired_seed.event_id,
            "event_type": "payment.succeeded",
            "tenant_id": str(expired_seed.tenant_id),
            "order_id": str(expired_seed.order_id),
            "order_no": expired_seed.order_no,
            "payment_id": str(expired_seed.payment_id),
            "amount_minor": expired_seed.amount_minor,
            "currency": expired_seed.currency,
            "status": "SUCCEEDED",
        }
        raw_body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        signature = hmac.new(
            settings.payment_webhook_secret.get_secret_value().encode(),
            timestamp.encode() + b"." + raw_body.encode(),
            hashlib.sha256,
        ).hexdigest()
        late = await payments.process_callback(
            raw_body=raw_body.encode(),
            signature=signature,
            timestamp=timestamp,
            client=client,
        )
        assert late.status == CallbackStatus.REJECTED
        assert late.order_status == OrderStatus.CANCELLED

        async with sessions() as db:
            async with db.begin():
                await db.execute(
                    text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
                    {"tenant_id": str(principal.tenant_id)},
                )
                inventory = await db.scalar(
                    select(Inventory).where(Inventory.ticket_type_id == ticket_id)
                )
                assert inventory is not None
                assert inventory.reserved_qty == 0
                assert inventory.sold_qty == 1

                first = await db.scalar(select(Order).where(Order.id == first_order.order.id))
                expired = await db.scalar(select(Order).where(Order.id == expired_order.order.id))
                assert first is not None and first.status == "PAID"
                assert expired is not None and expired.status == "CANCELLED"

                events = (
                    await db.scalars(
                        select(PaymentWebhookEvent)
                        .where(PaymentWebhookEvent.order_id.in_(order_ids))
                        .order_by(PaymentWebhookEvent.received_at)
                    )
                ).all()
                assert [event.status for event in events] == ["PROCESSED", "REJECTED"]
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
                        delete(PaymentWebhookEvent).where(
                            PaymentWebhookEvent.order_id.in_(order_ids)
                        )
                    )
                    await db.execute(delete(Payment).where(Payment.order_id.in_(order_ids)))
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
                        delete(IdempotencyRecord).where(
                            IdempotencyRecord.idempotency_key.like(f"%{suffix}%")
                        )
                    )
                    await db.execute(delete(Order).where(Order.id.in_(order_ids)))
                    await db.execute(delete(Inventory).where(Inventory.ticket_type_id == ticket_id))
                    await db.execute(delete(TicketType).where(TicketType.id == ticket_id))
                    await db.execute(delete(EventSession).where(EventSession.id == session_id))
                    await db.execute(delete(Event).where(Event.id == event_id))
                    await db.execute(delete(Venue).where(Venue.id == venue_id))
        await engine.dispose()
