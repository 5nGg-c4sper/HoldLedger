import asyncio
import logging
import time
from uuid import UUID

from celery.exceptions import Reject

from holdledger.application.reliability import OutboxMessage, ReliabilityService
from holdledger.application.ticketing import TicketingService
from holdledger.config import Settings
from holdledger.infrastructure.db.engine import create_database_engine
from holdledger.infrastructure.db.reliability_store import SqlReliabilityStore
from holdledger.infrastructure.db.ticketing_store import SqlTicketingStore
from holdledger.infrastructure.logging import bind_log_context
from holdledger.infrastructure.messaging.celery_app import celery_app
from holdledger.infrastructure.observability.metrics import (
    CONSUMER_FAILURES_TOTAL,
    CONSUMER_MESSAGES_TOTAL,
    CONSUMER_PROCESSING_SECONDS,
    ORDER_EXPIRED_TOTAL,
    ORDER_EXPIRY_RUNS_TOTAL,
)

logger = logging.getLogger(__name__)


@celery_app.task(name="holdledger.orders.expire")
def expire_pending_orders() -> dict[str, int]:
    try:
        count = asyncio.run(_expire_pending_orders())
    except Exception:
        ORDER_EXPIRY_RUNS_TOTAL.labels(outcome="failure").inc()
        logger.exception("order_expiry_failed")
        raise
    ORDER_EXPIRY_RUNS_TOTAL.labels(outcome="success").inc()
    ORDER_EXPIRED_TOTAL.inc(count)
    return {"expired_orders": count}


async def _expire_pending_orders() -> int:
    settings = Settings()
    engine = create_database_engine(settings)
    try:
        service = TicketingService(store=SqlTicketingStore(engine))
        count = await service.expire_all_tenants(
            limit_per_tenant=settings.order_expiry_batch_size,
        )
        logger.info("expired_pending_orders", extra={"count": count})
        return count
    finally:
        await engine.dispose()


@celery_app.task(
    bind=True,
    name="holdledger.notifications.send",
    max_retries=3,
)
def send_notification(
    self,
    *,
    event_id: str,
    event_type: str,
    tenant_id: str,
    payload: dict,
    trace_id: str | None = None,
    request_id: str | None = None,
) -> dict[str, str]:
    message = OutboxMessage(
        id=UUID(event_id),
        tenant_id=UUID(tenant_id),
        event_type=event_type,
        payload=payload,
        trace_id=trace_id,
        request_id=request_id,
        attempts=self.request.retries,
    )
    return _run_consumer(self, message, "notification")


@celery_app.task(
    bind=True,
    name="holdledger.refunds.process",
    max_retries=3,
)
def process_refund(
    self,
    *,
    event_id: str,
    event_type: str,
    tenant_id: str,
    payload: dict,
    trace_id: str | None = None,
    request_id: str | None = None,
) -> dict[str, str]:
    message = OutboxMessage(
        id=UUID(event_id),
        tenant_id=UUID(tenant_id),
        event_type=event_type,
        payload=payload,
        trace_id=trace_id,
        request_id=request_id,
        attempts=self.request.retries,
    )
    return _run_consumer(self, message, "refund")


def _run_consumer(task, message: OutboxMessage, consumer: str) -> dict[str, str]:
    started = time.perf_counter()
    with bind_log_context(request_id=message.request_id, trace_id=message.trace_id):
        try:
            result = asyncio.run(_consume(message, consumer))
        except Exception as exc:
            retries = task.request.retries
            exhausted = retries >= task.max_retries
            CONSUMER_FAILURES_TOTAL.labels(
                consumer=consumer,
                event_type=message.event_type,
                disposition="exhausted" if exhausted else "retry",
            ).inc()
            CONSUMER_PROCESSING_SECONDS.labels(consumer=consumer).observe(
                time.perf_counter() - started
            )
            logger.error(
                "consumer_retries_exhausted" if exhausted else "consumer_retry_scheduled",
                extra={
                    "consumer": consumer,
                    "event_type": message.event_type,
                    "message_id": str(message.id),
                    "retry_count": retries,
                    "exception_type": type(exc).__name__,
                },
            )
            if exhausted:
                raise Reject(exc, requeue=False) from exc
            raise task.retry(exc=exc, countdown=min(30, 2**retries)) from exc
        else:
            duration = time.perf_counter() - started
            CONSUMER_MESSAGES_TOTAL.labels(
                consumer=consumer,
                outcome=result.status.value,
            ).inc()
            CONSUMER_PROCESSING_SECONDS.labels(consumer=consumer).observe(duration)
            logger.info(
                "consumer_message_completed",
                extra={
                    "consumer": consumer,
                    "event_type": message.event_type,
                    "message_id": str(message.id),
                    "outcome": result.status.value,
                    "duration_ms": round(duration * 1000, 2),
                },
            )
            return {"status": result.status.value, "resource_id": str(result.resource_id)}


async def _consume(message: OutboxMessage, consumer: str):
    settings = Settings()
    engine = create_database_engine(settings)
    try:
        service = ReliabilityService(store=SqlReliabilityStore(engine))
        if consumer == "notification":
            return await service.consume_notification(message)
        return await service.consume_refund(message)
    finally:
        await engine.dispose()
