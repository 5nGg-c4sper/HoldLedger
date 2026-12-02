import asyncio
import logging
import os
import signal
import socket
from datetime import UTC, datetime
from uuid import uuid4

from holdledger.config import Settings
from holdledger.infrastructure.db.engine import create_database_engine
from holdledger.infrastructure.db.reliability_store import SqlReliabilityStore
from holdledger.infrastructure.logging import bind_log_context, configure_logging
from holdledger.infrastructure.messaging.celery_app import (
    celery_app,
    declare_broker_topology,
)
from holdledger.infrastructure.observability.metrics import (
    OUTBOX_BACKLOG,
    OUTBOX_OLDEST_UNPUBLISHED_AGE_SECONDS,
    OUTBOX_PUBLISH_TOTAL,
    OUTBOX_RELAY_LAST_SUCCESS_TIMESTAMP_SECONDS,
)
from holdledger.infrastructure.observability.server import start_metrics_server

logger = logging.getLogger(__name__)

ROUTES = {
    "ORDER_CREATED": ("holdledger.notifications.send", "holdledger.notifications"),
    "ORDER_PAID": ("holdledger.notifications.send", "holdledger.notifications"),
    "ORDER_CANCELLED": ("holdledger.notifications.send", "holdledger.notifications"),
    "REFUND_COMPLETED": ("holdledger.notifications.send", "holdledger.notifications"),
    "TEST_ALWAYS_FAIL": ("holdledger.notifications.send", "holdledger.notifications"),
    "REFUND_REQUESTED": ("holdledger.refunds.process", "holdledger.refunds"),
}


class OutboxRelay:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._engine = create_database_engine(settings)
        self._store = SqlReliabilityStore(self._engine)
        self._worker_id = f"{socket.gethostname()}:{os.getpid()}:{uuid4().hex[:8]}"

    async def run(self, stop: asyncio.Event) -> None:
        await asyncio.to_thread(declare_broker_topology)
        while not stop.is_set():
            published = await self.run_once()
            if published == 0:
                try:
                    await asyncio.wait_for(stop.wait(), timeout=1)
                except TimeoutError:
                    pass
        await self._engine.dispose()

    async def run_once(self) -> int:
        published = 0
        for tenant_id in await self._store.tenant_ids():
            events = await self._store.claim_outbox(
                tenant_id=tenant_id,
                worker_id=self._worker_id,
                limit=50,
            )
            for event in events:
                with bind_log_context(
                    request_id=event.request_id,
                    trace_id=event.trace_id,
                ):
                    route = ROUTES.get(event.event_type)
                    if route is None:
                        OUTBOX_PUBLISH_TOTAL.labels(
                            event_type=event.event_type,
                            outcome="unroutable",
                        ).inc()
                        await self._store.mark_outbox_failed(
                            tenant_id=event.tenant_id,
                            event_id=event.id,
                            attempts=event.attempts,
                            error=f"No route for event type {event.event_type}",
                        )
                        continue
                    task_name, queue = route
                    try:
                        await asyncio.to_thread(
                            celery_app.send_task,
                            task_name,
                            kwargs={
                                "event_id": str(event.id),
                                "event_type": event.event_type,
                                "tenant_id": str(event.tenant_id),
                                "payload": event.payload,
                                "trace_id": event.trace_id,
                                "request_id": event.request_id,
                            },
                            task_id=str(event.id),
                            queue=queue,
                        )
                    except Exception as exc:
                        OUTBOX_PUBLISH_TOTAL.labels(
                            event_type=event.event_type,
                            outcome="failed",
                        ).inc()
                        logger.exception(
                            "outbox_publish_failed",
                            extra={"event_id": str(event.id), "event_type": event.event_type},
                        )
                        await self._store.mark_outbox_failed(
                            tenant_id=event.tenant_id,
                            event_id=event.id,
                            attempts=event.attempts,
                            error=str(exc),
                        )
                    else:
                        OUTBOX_PUBLISH_TOTAL.labels(
                            event_type=event.event_type,
                            outcome="published",
                        ).inc()
                        logger.info(
                            "outbox_event_published",
                            extra={
                                "event_id": str(event.id),
                                "event_type": event.event_type,
                                "task_name": task_name,
                                "queue": queue,
                            },
                        )
                        await self._store.mark_outbox_published(
                            tenant_id=event.tenant_id,
                            event_id=event.id,
                        )
                        published += 1
        await self._refresh_outbox_metrics()
        return published

    async def _refresh_outbox_metrics(self) -> None:
        totals = {"PENDING": 0, "PROCESSING": 0, "PUBLISHED": 0, "FAILED": 0}
        oldest_unpublished = None
        for tenant_id in await self._store.tenant_ids():
            counts, tenant_oldest = await self._store.outbox_metrics_snapshot(tenant_id=tenant_id)
            for status, count in counts.items():
                totals[status] = totals.get(status, 0) + count
            if tenant_oldest is not None and (
                oldest_unpublished is None or tenant_oldest < oldest_unpublished
            ):
                oldest_unpublished = tenant_oldest
        for status, count in totals.items():
            OUTBOX_BACKLOG.labels(status=status).set(count)
        age = 0.0
        if oldest_unpublished is not None:
            age = max(0.0, datetime.now(UTC).timestamp() - oldest_unpublished.timestamp())
        OUTBOX_OLDEST_UNPUBLISHED_AGE_SECONDS.set(age)
        OUTBOX_RELAY_LAST_SUCCESS_TIMESTAMP_SECONDS.set(datetime.now(UTC).timestamp())


async def _main() -> None:
    settings = Settings()
    configure_logging(
        settings.log_level,
        service="holdledger-outbox-relay",
        environment=settings.app_env,
    )
    start_metrics_server(settings.outbox_metrics_port)
    relay = OutboxRelay(settings)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    logger.info("outbox_relay_started", extra={"worker_id": relay._worker_id})
    await relay.run(stop)
    logger.info("outbox_relay_stopped")


if __name__ == "__main__":
    asyncio.run(_main())
