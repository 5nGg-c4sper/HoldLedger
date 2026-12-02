import hashlib
import logging
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from holdledger.application.errors import ApplicationError
from holdledger.application.identity import RequestContext
from holdledger.application.reliability import (
    ConsumerResult,
    ConsumerStatus,
    NotificationPage,
    NotificationRecord,
    OutboxMessage,
    OutboxPage,
    OutboxRecord,
    RefundPage,
    RefundRecord,
)
from holdledger.domain.identity import Principal
from holdledger.domain.ticketing import OrderStatus, ensure_transition
from holdledger.infrastructure.db.models import (
    IdempotencyRecord,
    Notification,
    Order,
    OutboxEvent,
    ProcessedMessage,
    Refund,
    Tenant,
    User,
)
from holdledger.infrastructure.db.ticketing_store import _audit, _outbox

logger = logging.getLogger(__name__)


class SqlReliabilityStore:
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

    async def request_refund(
        self,
        *,
        principal: Principal,
        order_id: UUID,
        reason: str | None,
        idempotency_key: str,
        request_hash: str,
        client: RequestContext,
    ) -> RefundRecord:
        async with self._tenant_session(principal.tenant_id) as session:
            await _lock_scope(
                session,
                f"REFUND_CREATE:{principal.tenant_id}:{principal.user_id}:{idempotency_key}",
            )
            idempotency = await session.scalar(
                select(IdempotencyRecord).where(
                    IdempotencyRecord.tenant_id == principal.tenant_id,
                    IdempotencyRecord.user_id == principal.user_id,
                    IdempotencyRecord.operation == "REFUND_CREATE",
                    IdempotencyRecord.idempotency_key == idempotency_key,
                )
            )
            if idempotency is not None:
                if idempotency.request_hash != request_hash:
                    raise ApplicationError(
                        "IDEMPOTENCY_KEY_REUSED",
                        "This Idempotency-Key was already used with different refund data",
                        status_code=409,
                    )
                if idempotency.resource_id is None:
                    raise ApplicationError(
                        "IDEMPOTENCY_IN_PROGRESS",
                        "Refund request is still processing",
                        status_code=409,
                    )
                return await _refund_by_id(
                    session,
                    principal.tenant_id,
                    idempotency.resource_id,
                )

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
            existing = await session.scalar(
                select(Refund).where(
                    Refund.tenant_id == principal.tenant_id,
                    Refund.order_id == order.id,
                )
            )
            if existing is not None:
                return _refund_record(existing, order)
            if order.status != OrderStatus.PAID.value:
                raise ApplicationError(
                    "ORDER_NOT_REFUNDABLE",
                    "Only paid orders can be refunded",
                    status_code=409,
                )
            ensure_transition(OrderStatus(order.status), OrderStatus.REFUNDING)
            refund = Refund(
                tenant_id=principal.tenant_id,
                order_id=order.id,
                requested_by=principal.user_id,
                amount_minor=order.total_minor,
                currency=order.currency,
                status="REQUESTED",
                reason=reason,
            )
            session.add(refund)
            order.status = OrderStatus.REFUNDING.value
            order.version += 1
            await session.flush()
            idempotency = IdempotencyRecord(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                operation="REFUND_CREATE",
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                status="COMPLETED",
                resource_id=refund.id,
                response_status=201,
                response_body={"refund_id": str(refund.id), "order_id": str(order.id)},
                expires_at=datetime.now(UTC) + timedelta(days=1),
            )
            session.add(idempotency)
            session.add(
                _outbox(
                    principal.tenant_id,
                    "REFUND_REQUESTED",
                    "refund",
                    refund.id,
                    {
                        "refund_id": str(refund.id),
                        "order_id": str(order.id),
                        "order_no": order.order_no,
                    },
                    client,
                )
            )
            session.add(
                _audit(
                    principal.tenant_id,
                    principal.user_id,
                    "REFUND_REQUEST",
                    "refund",
                    refund.id,
                    client,
                    {"order_no": order.order_no, "amount_minor": refund.amount_minor},
                )
            )
            return _refund_record(refund, order)

    async def consume_notification(self, message: OutboxMessage) -> ConsumerResult:
        async with self._tenant_session(message.tenant_id) as session:
            previous = await _processed_message(session, "notification.send", message.id)
            if previous is not None:
                return ConsumerResult(
                    status=ConsumerStatus.DUPLICATE,
                    resource_id=previous.id,
                )
            if not await _outbox_exists(session, message):
                return ConsumerResult(
                    status=ConsumerStatus.IGNORED,
                    resource_id=None,
                )
            if message.event_type == "TEST_ALWAYS_FAIL":
                raise RuntimeError("Intentional notification consumer failure")
            if message.event_type not in {
                "ORDER_CREATED",
                "ORDER_PAID",
                "ORDER_CANCELLED",
                "REFUND_COMPLETED",
            }:
                raise ValueError(f"Unsupported notification event: {message.event_type}")
            order_id = UUID(str(message.payload["order_id"]))
            row = (
                await session.execute(
                    select(Order, User)
                    .join(User, User.id == Order.user_id)
                    .where(
                        Order.id == order_id,
                        Order.tenant_id == message.tenant_id,
                    )
                )
            ).first()
            if row is None:
                raise ValueError("Notification order does not exist")
            order, user = row
            subject, body = _notification_copy(message.event_type, order)
            notification = Notification(
                tenant_id=message.tenant_id,
                order_id=order.id,
                user_id=user.id,
                kind=message.event_type,
                recipient_email=user.email,
                subject=subject,
                body=body,
                status="SENT",
                sent_at=datetime.now(UTC),
            )
            session.add(notification)
            await session.flush()
            session.add(
                ProcessedMessage(
                    tenant_id=message.tenant_id,
                    consumer_name="notification.send",
                    message_id=str(message.id),
                )
            )
            logger.info(
                "notification_delivered",
                extra={
                    "notification_id": str(notification.id),
                    "order_no": order.order_no,
                    "kind": message.event_type,
                },
            )
            return ConsumerResult(
                status=ConsumerStatus.PROCESSED,
                resource_id=notification.id,
            )

    async def consume_refund(self, message: OutboxMessage) -> ConsumerResult:
        if message.event_type != "REFUND_REQUESTED":
            raise ValueError(f"Unsupported refund event: {message.event_type}")
        async with self._tenant_session(message.tenant_id) as session:
            previous = await _processed_message(session, "refund.process", message.id)
            if previous is not None:
                return ConsumerResult(
                    status=ConsumerStatus.DUPLICATE,
                    resource_id=previous.id,
                )
            if not await _outbox_exists(session, message):
                return ConsumerResult(
                    status=ConsumerStatus.IGNORED,
                    resource_id=None,
                )
            refund_id = UUID(str(message.payload["refund_id"]))
            refund = await session.scalar(
                select(Refund)
                .where(
                    Refund.id == refund_id,
                    Refund.tenant_id == message.tenant_id,
                )
                .with_for_update()
            )
            if refund is None:
                raise ValueError("Refund record does not exist")
            order = await session.scalar(
                select(Order)
                .where(
                    Order.id == refund.order_id,
                    Order.tenant_id == message.tenant_id,
                )
                .with_for_update()
            )
            if order is None:
                raise ValueError("Refund order does not exist")
            if order.status == OrderStatus.REFUNDED.value or refund.status == "SUCCEEDED":
                session.add(
                    ProcessedMessage(
                        tenant_id=message.tenant_id,
                        consumer_name="refund.process",
                        message_id=str(message.id),
                    )
                )
                return ConsumerResult(
                    status=ConsumerStatus.DUPLICATE,
                    resource_id=refund.id,
                )
            if order.status != OrderStatus.REFUNDING.value:
                raise ValueError(f"Order cannot refund from state {order.status}")
            ensure_transition(OrderStatus.REFUNDING, OrderStatus.REFUNDED)
            refund.status = "SUCCEEDED"
            refund.provider_refund_id = f"refund_{uuid4().hex}"
            refund.processed_at = datetime.now(UTC)
            order.status = OrderStatus.REFUNDED.value
            order.version += 1
            session.add(
                _outbox(
                    message.tenant_id,
                    "REFUND_COMPLETED",
                    "refund",
                    refund.id,
                    {
                        "refund_id": str(refund.id),
                        "order_id": str(order.id),
                        "order_no": order.order_no,
                    },
                    RequestContext(None, "celery:refund", message.request_id, message.trace_id),
                )
            )
            session.add(
                ProcessedMessage(
                    tenant_id=message.tenant_id,
                    consumer_name="refund.process",
                    message_id=str(message.id),
                )
            )
            session.add(
                _audit(
                    message.tenant_id,
                    refund.requested_by,
                    "REFUND_COMPLETED",
                    "refund",
                    refund.id,
                    RequestContext(None, "celery:refund", message.request_id, message.trace_id),
                    {"order_no": order.order_no, "amount_minor": refund.amount_minor},
                )
            )
            return ConsumerResult(
                status=ConsumerStatus.PROCESSED,
                resource_id=refund.id,
            )

    async def list_refunds(
        self,
        *,
        tenant_id: UUID,
        limit: int,
        offset: int,
    ) -> RefundPage:
        async with self._tenant_session(tenant_id) as session:
            total = await session.scalar(
                select(func.count()).select_from(Refund).where(Refund.tenant_id == tenant_id)
            )
            rows = (
                await session.execute(
                    select(Refund, Order)
                    .join(Order, Order.id == Refund.order_id)
                    .where(Refund.tenant_id == tenant_id)
                    .order_by(Refund.created_at.desc(), Refund.id.desc())
                    .limit(limit)
                    .offset(offset)
                )
            ).all()
            return RefundPage(
                items=[_refund_record(refund, order) for refund, order in rows],
                total=total or 0,
            )

    async def list_notifications(
        self,
        *,
        tenant_id: UUID,
        limit: int,
        offset: int,
    ) -> NotificationPage:
        async with self._tenant_session(tenant_id) as session:
            total = await session.scalar(
                select(func.count())
                .select_from(Notification)
                .where(Notification.tenant_id == tenant_id)
            )
            rows = (
                await session.execute(
                    select(Notification, Order)
                    .join(Order, Order.id == Notification.order_id)
                    .where(Notification.tenant_id == tenant_id)
                    .order_by(Notification.created_at.desc(), Notification.id.desc())
                    .limit(limit)
                    .offset(offset)
                )
            ).all()
            return NotificationPage(
                items=[
                    NotificationRecord(
                        id=notification.id,
                        order_id=notification.order_id,
                        order_no=order.order_no,
                        kind=notification.kind,
                        recipient_email=notification.recipient_email,
                        subject=notification.subject,
                        body=notification.body,
                        status=notification.status,
                        sent_at=notification.sent_at,
                    )
                    for notification, order in rows
                ],
                total=total or 0,
            )

    async def list_outbox(
        self,
        *,
        tenant_id: UUID,
        limit: int,
        offset: int,
    ) -> OutboxPage:
        async with self._tenant_session(tenant_id) as session:
            total = await session.scalar(
                select(func.count())
                .select_from(OutboxEvent)
                .where(OutboxEvent.tenant_id == tenant_id)
            )
            events = (
                await session.scalars(
                    select(OutboxEvent)
                    .where(OutboxEvent.tenant_id == tenant_id)
                    .order_by(OutboxEvent.created_at.desc(), OutboxEvent.id.desc())
                    .limit(limit)
                    .offset(offset)
                )
            ).all()
            return OutboxPage(
                items=[_outbox_record(event) for event in events],
                total=total or 0,
            )

    async def enqueue_test_failure(
        self,
        *,
        tenant_id: UUID,
        actor_user_id: UUID,
        client: RequestContext,
    ) -> UUID:
        async with self._tenant_session(tenant_id) as session:
            event = _outbox(
                tenant_id,
                "TEST_ALWAYS_FAIL",
                "test",
                uuid4(),
                {"message": "intentional dead letter test"},
                client,
            )
            session.add(event)
            session.add(
                _audit(
                    tenant_id,
                    actor_user_id,
                    "DEAD_LETTER_TEST",
                    "outbox",
                    event.id,
                    client,
                    {},
                )
            )
            await session.flush()
            return event.id

    async def tenant_ids(self) -> Sequence[UUID]:
        async with self._sessions() as session:
            return (await session.scalars(select(Tenant.id))).all()

    async def outbox_metrics_snapshot(
        self,
        *,
        tenant_id: UUID,
    ) -> tuple[dict[str, int], datetime | None]:
        async with self._tenant_session(tenant_id) as session:
            rows = (
                await session.execute(
                    select(
                        OutboxEvent.status,
                        func.count(),
                        func.min(OutboxEvent.created_at),
                    )
                    .where(OutboxEvent.tenant_id == tenant_id)
                    .group_by(OutboxEvent.status)
                )
            ).all()
        counts = {status: count for status, count, _oldest in rows}
        unpublished = [
            oldest
            for status, _count, oldest in rows
            if status != "PUBLISHED" and oldest is not None
        ]
        return counts, min(unpublished) if unpublished else None

    async def claim_outbox(
        self,
        *,
        tenant_id: UUID,
        worker_id: str,
        limit: int,
        stale_after_seconds: int = 60,
    ) -> Sequence[OutboxMessage]:
        now = datetime.now(UTC)
        stale_before = now - timedelta(seconds=stale_after_seconds)
        async with self._tenant_session(tenant_id) as session:
            events = (
                await session.scalars(
                    select(OutboxEvent)
                    .where(
                        OutboxEvent.tenant_id == tenant_id,
                        OutboxEvent.available_at <= now,
                        (
                            OutboxEvent.status.in_(["PENDING", "FAILED"])
                            | (
                                (OutboxEvent.status == "PROCESSING")
                                & (OutboxEvent.locked_at < stale_before)
                            )
                        ),
                    )
                    .order_by(OutboxEvent.created_at, OutboxEvent.id)
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
            ).all()
            for event in events:
                event.status = "PROCESSING"
                event.locked_at = now
                event.locked_by = worker_id
                event.attempts += 1
            await session.flush()
            return [
                OutboxMessage(
                    id=event.id,
                    tenant_id=event.tenant_id,
                    event_type=event.event_type,
                    payload=event.payload,
                    trace_id=event.trace_id,
                    request_id=event.request_id,
                    attempts=event.attempts,
                )
                for event in events
            ]

    async def mark_outbox_published(
        self,
        *,
        tenant_id: UUID,
        event_id: UUID,
    ) -> None:
        async with self._tenant_session(tenant_id) as session:
            await session.execute(
                update(OutboxEvent)
                .where(
                    OutboxEvent.tenant_id == tenant_id,
                    OutboxEvent.id == event_id,
                )
                .values(
                    status="PUBLISHED",
                    published_at=datetime.now(UTC),
                    locked_at=None,
                    locked_by=None,
                    last_error=None,
                )
            )

    async def mark_outbox_failed(
        self,
        *,
        tenant_id: UUID,
        event_id: UUID,
        attempts: int,
        error: str,
    ) -> None:
        delay = min(300, 2 ** min(attempts, 8))
        async with self._tenant_session(tenant_id) as session:
            await session.execute(
                update(OutboxEvent)
                .where(
                    OutboxEvent.tenant_id == tenant_id,
                    OutboxEvent.id == event_id,
                )
                .values(
                    status="FAILED",
                    available_at=datetime.now(UTC) + timedelta(seconds=delay),
                    locked_at=None,
                    locked_by=None,
                    last_error=error[:2000],
                )
            )


async def _lock_scope(session: AsyncSession, material: str) -> None:
    lock_key = int.from_bytes(
        hashlib.sha256(material.encode()).digest()[:8],
        byteorder="big",
        signed=True,
    )
    await session.execute(
        text("SELECT pg_advisory_xact_lock(:key)"),
        {"key": lock_key},
    )


async def _processed_message(
    session: AsyncSession,
    consumer_name: str,
    message_id: UUID,
) -> ProcessedMessage | None:
    return await session.scalar(
        select(ProcessedMessage).where(
            ProcessedMessage.consumer_name == consumer_name,
            ProcessedMessage.message_id == str(message_id),
        )
    )


async def _outbox_exists(
    session: AsyncSession,
    message: OutboxMessage,
) -> bool:
    event_id = await session.scalar(
        select(OutboxEvent.id).where(
            OutboxEvent.id == message.id,
            OutboxEvent.tenant_id == message.tenant_id,
        )
    )
    return event_id is not None


async def _refund_by_id(
    session: AsyncSession,
    tenant_id: UUID,
    refund_id: UUID,
) -> RefundRecord:
    row = (
        await session.execute(
            select(Refund, Order)
            .join(Order, Order.id == Refund.order_id)
            .where(Refund.id == refund_id, Refund.tenant_id == tenant_id)
        )
    ).first()
    if row is None:
        raise ApplicationError(
            "REFUND_NOT_FOUND",
            "Refund was not found in this tenant",
            status_code=404,
        )
    return _refund_record(*row)


def _refund_record(refund: Refund, order: Order) -> RefundRecord:
    return RefundRecord(
        id=refund.id,
        order_id=order.id,
        order_no=order.order_no,
        amount_minor=refund.amount_minor,
        currency=refund.currency,
        status=refund.status,
        reason=refund.reason,
        provider_refund_id=refund.provider_refund_id,
        created_at=refund.created_at,
        processed_at=refund.processed_at,
    )


def _outbox_record(event: OutboxEvent) -> OutboxRecord:
    return OutboxRecord(
        id=event.id,
        event_type=event.event_type,
        aggregate_type=event.aggregate_type,
        aggregate_id=event.aggregate_id,
        status=event.status,
        attempts=event.attempts,
        available_at=event.available_at,
        published_at=event.published_at,
        last_error=event.last_error,
        created_at=event.created_at,
    )


def _notification_copy(event_type: str, order: Order) -> tuple[str, str]:
    if event_type == "ORDER_CREATED":
        return (
            f"订单已创建 {order.order_no}",
            f"订单 {order.order_no} 已创建，请在 15 分钟内完成支付。",
        )
    if event_type == "ORDER_PAID":
        return (
            f"支付成功 {order.order_no}",
            f"订单 {order.order_no} 已支付成功。",
        )
    if event_type == "ORDER_CANCELLED":
        return (
            f"订单已取消 {order.order_no}",
            f"订单 {order.order_no} 已取消，预占库存已释放。",
        )
    return (
        f"退款完成 {order.order_no}",
        f"订单 {order.order_no} 的退款已处理完成。",
    )
