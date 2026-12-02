from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, status

from holdledger.api.dependencies import (
    ReliabilityServiceDep,
    request_context,
    require_permission,
)
from holdledger.api.schemas.reliability import (
    DeadLetterTestResponse,
    NotificationPageResponse,
    OutboxPageResponse,
    RefundCreateRequest,
    RefundPageResponse,
    RefundResponse,
)
from holdledger.application.errors import ApplicationError
from holdledger.domain.identity import Permission, Principal

router = APIRouter(tags=["reliability"])

RefundRequesters = Annotated[
    Principal,
    Depends(require_permission(Permission.ORDER_REFUND)),
]
NotificationReaders = Annotated[
    Principal,
    Depends(require_permission(Permission.NOTIFICATION_READ)),
]
OutboxReaders = Annotated[
    Principal,
    Depends(require_permission(Permission.OUTBOX_READ)),
]


@router.post(
    "/orders/{order_id}/refund",
    response_model=RefundResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Request a refund for a paid order and enqueue an outbox event",
)
async def request_refund(
    order_id: UUID,
    payload: RefundCreateRequest,
    request: Request,
    principal: RefundRequesters,
    reliability: ReliabilityServiceDep,
    idempotency_key: Annotated[
        str,
        Header(alias="Idempotency-Key", min_length=8, max_length=128),
    ],
) -> RefundResponse:
    record = await reliability.request_refund(
        principal=principal,
        order_id=order_id,
        reason=payload.reason,
        idempotency_key=idempotency_key,
        client=request_context(request),
    )
    return RefundResponse.from_record(record)


@router.get(
    "/admin/refunds",
    response_model=RefundPageResponse,
)
async def list_refunds(
    principal: NotificationReaders,
    reliability: ReliabilityServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> RefundPageResponse:
    page = await reliability.list_refunds(
        principal=principal,
        limit=limit,
        offset=offset,
    )
    return RefundPageResponse.from_page(page, limit=limit, offset=offset)


@router.get(
    "/admin/notifications",
    response_model=NotificationPageResponse,
)
async def list_notifications(
    principal: NotificationReaders,
    reliability: ReliabilityServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> NotificationPageResponse:
    page = await reliability.list_notifications(
        principal=principal,
        limit=limit,
        offset=offset,
    )
    return NotificationPageResponse.from_page(page, limit=limit, offset=offset)


@router.get(
    "/admin/outbox-events",
    response_model=OutboxPageResponse,
)
async def list_outbox_events(
    principal: OutboxReaders,
    reliability: ReliabilityServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> OutboxPageResponse:
    page = await reliability.list_outbox(
        principal=principal,
        limit=limit,
        offset=offset,
    )
    return OutboxPageResponse.from_page(page, limit=limit, offset=offset)


@router.post(
    "/dev/outbox/fail-test",
    response_model=DeadLetterTestResponse,
)
async def enqueue_dead_letter_test(
    request: Request,
    principal: OutboxReaders,
    reliability: ReliabilityServiceDep,
) -> DeadLetterTestResponse:
    if not request.app.state.settings.payment_simulator_enabled:
        raise ApplicationError(
            "DEMO_TOOLS_DISABLED",
            "Development tools are disabled",
            status_code=404,
        )
    event_id = await reliability.enqueue_test_failure(
        principal=principal,
        client=request_context(request),
    )
    return DeadLetterTestResponse(
        event_id=event_id,
        message="Failure event queued for retry and DLQ validation",
    )
