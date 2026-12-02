import hashlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from holdledger.application.errors import ApplicationError
from holdledger.application.identity import RequestContext
from holdledger.application.payments import (
    CallbackStatus,
    PaymentCallbackResult,
    SimulatedPaymentSeed,
)
from holdledger.domain.ticketing import InventoryMovementType, OrderStatus, ensure_transition
from holdledger.infrastructure.db.models import (
    Inventory,
    InventoryMovement,
    Order,
    OrderItem,
    Payment,
    PaymentWebhookEvent,
    TicketType,
)
from holdledger.infrastructure.db.ticketing_store import _audit, _outbox


class SqlPaymentStore:
    def __init__(self, engine: AsyncEngine, *, provider: str) -> None:
        self._sessions = async_sessionmaker(engine, expire_on_commit=False)
        self._provider = provider

    @asynccontextmanager
    async def _tenant_session(self, tenant_id: UUID) -> AsyncIterator[AsyncSession]:
        async with self._sessions() as session:
            async with session.begin():
                await session.execute(
                    text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
                    {"tenant_id": str(tenant_id)},
                )
                yield session

    async def prepare_simulated_payment(
        self,
        *,
        tenant_id: UUID,
        order_id: UUID,
    ) -> SimulatedPaymentSeed:
        async with self._tenant_session(tenant_id) as session:
            order = await session.scalar(
                select(Order)
                .where(Order.id == order_id, Order.tenant_id == tenant_id)
                .with_for_update()
            )
            if order is None:
                raise ApplicationError(
                    "ORDER_NOT_FOUND",
                    "Order was not found in this tenant",
                    status_code=404,
                )
            if order.status != OrderStatus.PENDING_PAYMENT.value:
                raise ApplicationError(
                    "ORDER_NOT_PAYABLE",
                    "Only pending-payment orders can be paid",
                    status_code=409,
                )
            payment = await session.scalar(
                select(Payment).where(
                    Payment.tenant_id == tenant_id,
                    Payment.order_id == order.id,
                    Payment.provider == self._provider,
                )
            )
            if payment is None:
                payment = Payment(
                    tenant_id=tenant_id,
                    order_id=order.id,
                    provider=self._provider,
                    provider_payment_id=f"mockpay_{uuid4().hex}",
                    amount_minor=order.total_minor,
                    currency=order.currency,
                    status="CREATED",
                )
                session.add(payment)
                await session.flush()
            return SimulatedPaymentSeed(
                tenant_id=tenant_id,
                order_id=order.id,
                order_no=order.order_no,
                payment_id=payment.id,
                event_id=f"evt_{payment.id.hex}",
                amount_minor=payment.amount_minor,
                currency=payment.currency,
            )

    async def process_payment_callback(
        self,
        *,
        payload: dict,
        payload_hash: str,
        client: RequestContext,
    ) -> PaymentCallbackResult:
        try:
            tenant_id = UUID(payload["tenant_id"])
            order_id = UUID(payload["order_id"])
            payment_id = UUID(payload["payment_id"])
            amount_minor = int(payload["amount_minor"])
        except (TypeError, ValueError) as exc:
            raise ApplicationError(
                "PAYMENT_PAYLOAD_INVALID",
                "Payment callback contains invalid identifiers",
                status_code=400,
            ) from exc

        provider = str(payload["provider"])
        event_id = str(payload["event_id"])
        event_type = str(payload["event_type"])
        payload_currency = str(payload["currency"])

        async with self._tenant_session(tenant_id) as session:
            await self._lock_event(session, tenant_id, provider, event_id)
            existing_event = await session.scalar(
                select(PaymentWebhookEvent).where(
                    PaymentWebhookEvent.tenant_id == tenant_id,
                    PaymentWebhookEvent.provider == provider,
                    PaymentWebhookEvent.event_id == event_id,
                )
            )
            if existing_event is not None:
                if existing_event.payload_hash != payload_hash:
                    raise ApplicationError(
                        "PAYMENT_EVENT_CONFLICT",
                        "Payment event ID was reused with a different payload",
                        status_code=409,
                    )
                order = await session.scalar(
                    select(Order).where(
                        Order.id == existing_event.order_id,
                        Order.tenant_id == tenant_id,
                    )
                )
                if existing_event.status in {"PROCESSED", "DUPLICATE"}:
                    return PaymentCallbackResult(
                        status=CallbackStatus.DUPLICATE,
                        order_id=existing_event.order_id,
                        order_status=order.status if order else "UNKNOWN",
                        reason=existing_event.outcome or "ALREADY_PROCESSED",
                    )
                return PaymentCallbackResult(
                    status=CallbackStatus.REJECTED,
                    order_id=existing_event.order_id,
                    order_status=order.status if order else "UNKNOWN",
                    reason=existing_event.outcome or "PREVIOUSLY_REJECTED",
                )

            order = await session.scalar(
                select(Order)
                .where(
                    Order.id == order_id,
                    Order.tenant_id == tenant_id,
                    Order.order_no == str(payload["order_no"]),
                )
                .with_for_update()
            )
            if order is None:
                raise ApplicationError(
                    "PAYMENT_ORDER_NOT_FOUND",
                    "Payment references an unknown order",
                    status_code=404,
                )
            event = PaymentWebhookEvent(
                tenant_id=tenant_id,
                provider=provider,
                event_id=event_id,
                order_id=order.id,
                event_type=event_type,
                payload_hash=payload_hash,
                status="PROCESSING",
            )
            session.add(event)
            await session.flush()

            payment = await session.scalar(
                select(Payment)
                .where(
                    Payment.id == payment_id,
                    Payment.tenant_id == tenant_id,
                    Payment.order_id == order.id,
                    Payment.provider == provider,
                )
                .with_for_update()
            )
            validation_error = self._validate_payment(
                order=order,
                payment=payment,
                amount_minor=amount_minor,
                currency=payload_currency,
            )
            if validation_error:
                return self._reject_event(
                    session,
                    event,
                    order,
                    payment=payment,
                    reason=validation_error,
                    client=client,
                )

            if order.status == OrderStatus.PAID.value:
                event.status = "DUPLICATE"
                event.outcome = "ALREADY_PAID"
                event.processed_at = datetime.now(UTC)
                return PaymentCallbackResult(
                    status=CallbackStatus.DUPLICATE,
                    order_id=order.id,
                    order_status=order.status,
                    reason="ALREADY_PAID",
                )
            if order.status != OrderStatus.PENDING_PAYMENT.value:
                return self._reject_event(
                    session,
                    event,
                    order,
                    payment=payment,
                    reason=f"ORDER_{order.status}",
                    client=client,
                )

            ensure_transition(OrderStatus(order.status), OrderStatus.PAID)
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
                inventory.sold_qty += order_item.quantity
                inventory.version += 1
                session.add(
                    InventoryMovement(
                        tenant_id=tenant_id,
                        inventory_id=inventory.id,
                        order_item_id=order_item.id,
                        movement_type=InventoryMovementType.CONFIRM_SALE.value,
                        quantity=order_item.quantity,
                    )
                )
            order.status = OrderStatus.PAID.value
            order.version += 1
            payment.status = "SUCCEEDED"
            payment.paid_at = datetime.now(UTC)
            event.status = "PROCESSED"
            event.outcome = "PAID"
            event.processed_at = datetime.now(UTC)
            session.add(
                _audit(
                    tenant_id,
                    order.user_id,
                    "PAYMENT_CALLBACK",
                    "order",
                    order.id,
                    client,
                    {
                        "event_id": event_id,
                        "payment_id": str(payment.id),
                        "amount_minor": amount_minor,
                    },
                )
            )
            session.add(
                _outbox(
                    tenant_id,
                    "ORDER_PAID",
                    "order",
                    order.id,
                    {
                        "order_id": str(order.id),
                        "order_no": order.order_no,
                        "amount_minor": order.total_minor,
                    },
                    client,
                )
            )
            return PaymentCallbackResult(
                status=CallbackStatus.PROCESSED,
                order_id=order.id,
                order_status=order.status,
                reason="PAID",
            )

    async def _lock_event(
        self,
        session: AsyncSession,
        tenant_id: UUID,
        provider: str,
        event_id: str,
    ) -> None:
        material = f"PAYMENT_CALLBACK:{tenant_id}:{provider}:{event_id}".encode()
        lock_key = int.from_bytes(
            hashlib.sha256(material).digest()[:8],
            byteorder="big",
            signed=True,
        )
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:key)"),
            {"key": lock_key},
        )

    def _validate_payment(
        self,
        *,
        order: Order,
        payment: Payment | None,
        amount_minor: int,
        currency: str,
    ) -> str | None:
        if payment is None:
            return "PAYMENT_NOT_FOUND"
        if amount_minor != order.total_minor or amount_minor != payment.amount_minor:
            return "AMOUNT_MISMATCH"
        if currency != order.currency or currency != payment.currency:
            return "CURRENCY_MISMATCH"
        return None

    def _reject_event(
        self,
        session: AsyncSession,
        event: PaymentWebhookEvent,
        order: Order,
        *,
        payment: Payment,
        reason: str,
        client: RequestContext,
    ) -> PaymentCallbackResult:
        event.status = "REJECTED"
        event.outcome = reason
        event.processed_at = datetime.now(UTC)
        payment.status = "FAILED"
        session.add(
            _audit(
                order.tenant_id,
                order.user_id,
                "PAYMENT_CALLBACK_REJECTED",
                "order",
                order.id,
                client,
                {
                    "event_id": event.event_id,
                    "payment_id": str(payment.id),
                    "reason": reason,
                },
            )
        )
        return PaymentCallbackResult(
            status=CallbackStatus.REJECTED,
            order_id=order.id,
            order_status=order.status,
            reason=reason,
        )
