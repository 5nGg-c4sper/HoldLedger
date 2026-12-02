import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from holdledger.application.identity import RequestContext
from holdledger.domain.identity import Principal


class ConsumerStatus(StrEnum):
    PROCESSED = "PROCESSED"
    DUPLICATE = "DUPLICATE"
    IGNORED = "IGNORED"


@dataclass(frozen=True, slots=True)
class OutboxMessage:
    id: UUID
    tenant_id: UUID
    event_type: str
    payload: dict
    trace_id: str | None
    request_id: str | None
    attempts: int


@dataclass(frozen=True, slots=True)
class ConsumerResult:
    status: ConsumerStatus
    resource_id: UUID | None


@dataclass(frozen=True, slots=True)
class RefundRecord:
    id: UUID
    order_id: UUID
    order_no: str
    amount_minor: int
    currency: str
    status: str
    reason: str | None
    provider_refund_id: str | None
    created_at: datetime
    processed_at: datetime | None


@dataclass(frozen=True, slots=True)
class NotificationRecord:
    id: UUID
    order_id: UUID
    order_no: str
    kind: str
    recipient_email: str
    subject: str
    body: str
    status: str
    sent_at: datetime


@dataclass(frozen=True, slots=True)
class OutboxRecord:
    id: UUID
    event_type: str
    aggregate_type: str
    aggregate_id: UUID
    status: str
    attempts: int
    available_at: datetime
    published_at: datetime | None
    last_error: str | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class RefundPage:
    items: Sequence[RefundRecord]
    total: int


@dataclass(frozen=True, slots=True)
class NotificationPage:
    items: Sequence[NotificationRecord]
    total: int


@dataclass(frozen=True, slots=True)
class OutboxPage:
    items: Sequence[OutboxRecord]
    total: int


class ReliabilityStore(Protocol):
    async def request_refund(
        self,
        *,
        principal: Principal,
        order_id: UUID,
        reason: str | None,
        idempotency_key: str,
        request_hash: str,
        client: RequestContext,
    ) -> RefundRecord: ...

    async def consume_notification(self, message: OutboxMessage) -> ConsumerResult: ...

    async def consume_refund(self, message: OutboxMessage) -> ConsumerResult: ...

    async def list_refunds(
        self,
        *,
        tenant_id: UUID,
        limit: int,
        offset: int,
    ) -> RefundPage: ...

    async def list_notifications(
        self,
        *,
        tenant_id: UUID,
        limit: int,
        offset: int,
    ) -> NotificationPage: ...

    async def list_outbox(
        self,
        *,
        tenant_id: UUID,
        limit: int,
        offset: int,
    ) -> OutboxPage: ...

    async def enqueue_test_failure(
        self,
        *,
        tenant_id: UUID,
        actor_user_id: UUID,
        client: RequestContext,
    ) -> UUID: ...


class ReliabilityService:
    def __init__(self, store: ReliabilityStore) -> None:
        self._store = store

    async def request_refund(
        self,
        *,
        principal: Principal,
        order_id: UUID,
        reason: str | None,
        idempotency_key: str,
        client: RequestContext,
    ) -> RefundRecord:
        normalized = json.dumps(
            {"order_id": str(order_id), "reason": reason or ""},
            sort_keys=True,
            separators=(",", ":"),
        )
        request_hash = hashlib.sha256(normalized.encode()).hexdigest()
        return await self._store.request_refund(
            principal=principal,
            order_id=order_id,
            reason=reason,
            idempotency_key=idempotency_key.strip(),
            request_hash=request_hash,
            client=client,
        )

    async def consume_notification(self, message: OutboxMessage) -> ConsumerResult:
        return await self._store.consume_notification(message)

    async def consume_refund(self, message: OutboxMessage) -> ConsumerResult:
        return await self._store.consume_refund(message)

    async def list_refunds(
        self,
        *,
        principal: Principal,
        limit: int,
        offset: int,
    ) -> RefundPage:
        return await self._store.list_refunds(
            tenant_id=principal.tenant_id,
            limit=limit,
            offset=offset,
        )

    async def list_notifications(
        self,
        *,
        principal: Principal,
        limit: int,
        offset: int,
    ) -> NotificationPage:
        return await self._store.list_notifications(
            tenant_id=principal.tenant_id,
            limit=limit,
            offset=offset,
        )

    async def list_outbox(
        self,
        *,
        principal: Principal,
        limit: int,
        offset: int,
    ) -> OutboxPage:
        return await self._store.list_outbox(
            tenant_id=principal.tenant_id,
            limit=limit,
            offset=offset,
        )

    async def enqueue_test_failure(
        self,
        *,
        principal: Principal,
        client: RequestContext,
    ) -> UUID:
        return await self._store.enqueue_test_failure(
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            client=client,
        )
