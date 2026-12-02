from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from holdledger.application.reliability import (
    NotificationPage,
    NotificationRecord,
    OutboxPage,
    OutboxRecord,
    RefundPage,
    RefundRecord,
)


class RefundCreateRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class RefundResponse(BaseModel):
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

    @classmethod
    def from_record(cls, record: RefundRecord) -> "RefundResponse":
        return cls(
            id=record.id,
            order_id=record.order_id,
            order_no=record.order_no,
            amount_minor=record.amount_minor,
            currency=record.currency,
            status=record.status,
            reason=record.reason,
            provider_refund_id=record.provider_refund_id,
            created_at=record.created_at,
            processed_at=record.processed_at,
        )


class RefundPageResponse(BaseModel):
    items: list[RefundResponse]
    total: int
    limit: int
    offset: int

    @classmethod
    def from_page(
        cls,
        page: RefundPage,
        *,
        limit: int,
        offset: int,
    ) -> "RefundPageResponse":
        return cls(
            items=[RefundResponse.from_record(item) for item in page.items],
            total=page.total,
            limit=limit,
            offset=offset,
        )


class NotificationResponse(BaseModel):
    id: UUID
    order_id: UUID
    order_no: str
    kind: str
    recipient_email: str
    subject: str
    body: str
    status: str
    sent_at: datetime

    @classmethod
    def from_record(cls, record: NotificationRecord) -> "NotificationResponse":
        return cls(
            id=record.id,
            order_id=record.order_id,
            order_no=record.order_no,
            kind=record.kind,
            recipient_email=record.recipient_email,
            subject=record.subject,
            body=record.body,
            status=record.status,
            sent_at=record.sent_at,
        )


class NotificationPageResponse(BaseModel):
    items: list[NotificationResponse]
    total: int
    limit: int
    offset: int

    @classmethod
    def from_page(
        cls,
        page: NotificationPage,
        *,
        limit: int,
        offset: int,
    ) -> "NotificationPageResponse":
        return cls(
            items=[NotificationResponse.from_record(item) for item in page.items],
            total=page.total,
            limit=limit,
            offset=offset,
        )


class OutboxResponse(BaseModel):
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

    @classmethod
    def from_record(cls, record: OutboxRecord) -> "OutboxResponse":
        return cls(
            id=record.id,
            event_type=record.event_type,
            aggregate_type=record.aggregate_type,
            aggregate_id=record.aggregate_id,
            status=record.status,
            attempts=record.attempts,
            available_at=record.available_at,
            published_at=record.published_at,
            last_error=record.last_error,
            created_at=record.created_at,
        )


class OutboxPageResponse(BaseModel):
    items: list[OutboxResponse]
    total: int
    limit: int
    offset: int

    @classmethod
    def from_page(
        cls,
        page: OutboxPage,
        *,
        limit: int,
        offset: int,
    ) -> "OutboxPageResponse":
        return cls(
            items=[OutboxResponse.from_record(item) for item in page.items],
            total=page.total,
            limit=limit,
            offset=offset,
        )


class DeadLetterTestResponse(BaseModel):
    event_id: UUID
    message: str
