from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status

from holdledger.api.dependencies import (
    TicketingServiceDep,
    request_context,
    require_permission,
)
from holdledger.api.schemas.ticketing import (
    CatalogResponse,
    OrderCreateRequest,
    OrderPageResponse,
    OrderResponse,
)
from holdledger.application.errors import ApplicationError
from holdledger.domain.identity import Permission, Principal
from holdledger.domain.ticketing import OrderLineRequest
from holdledger.infrastructure.observability.metrics import record_order_outcome

router = APIRouter(tags=["catalog and orders"])

CatalogReaders = Annotated[
    Principal,
    Depends(require_permission(Permission.CATALOG_READ)),
]
OrderCreators = Annotated[
    Principal,
    Depends(require_permission(Permission.ORDER_CREATE)),
]
OrderReaders = Annotated[
    Principal,
    Depends(require_permission(Permission.ORDER_READ)),
]
OrderCancellers = Annotated[
    Principal,
    Depends(require_permission(Permission.ORDER_CANCEL)),
]


@router.get(
    "/catalog",
    response_model=CatalogResponse,
    summary="Read the authenticated tenant ticket catalog",
)
async def catalog(
    principal: CatalogReaders,
    ticketing: TicketingServiceDep,
) -> CatalogResponse:
    return CatalogResponse.from_record(await ticketing.catalog(principal))


@router.post(
    "/orders",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an order and atomically reserve inventory",
)
async def create_order(
    payload: OrderCreateRequest,
    request: Request,
    response: Response,
    principal: OrderCreators,
    ticketing: TicketingServiceDep,
    idempotency_key: Annotated[
        str,
        Header(alias="Idempotency-Key", min_length=8, max_length=128),
    ],
) -> OrderResponse:
    settings = request.app.state.settings
    try:
        result = await ticketing.create_order(
            principal=principal,
            idempotency_key=idempotency_key,
            lines=[
                OrderLineRequest(
                    ticket_type_id=item.ticket_type_id,
                    quantity=item.quantity,
                )
                for item in payload.items
            ],
            expires_at=datetime.now(UTC) + timedelta(minutes=settings.order_hold_minutes),
            client=request_context(request),
        )
    except ApplicationError as exc:
        if exc.code == "INVENTORY_INSUFFICIENT":
            record_order_outcome("inventory_conflict")
        else:
            record_order_outcome("rejected")
        raise
    else:
        record_order_outcome("replayed" if result.replayed else "created")
    response.headers["Idempotency-Replayed"] = str(result.replayed).lower()
    return OrderResponse.from_record(result.order)


@router.get(
    "/orders",
    response_model=OrderPageResponse,
    summary="List orders in the authenticated tenant",
)
async def list_orders(
    principal: OrderReaders,
    ticketing: TicketingServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> OrderPageResponse:
    page = await ticketing.list_orders(principal=principal, limit=limit, offset=offset)
    return OrderPageResponse.from_page(page, limit=limit, offset=offset)


@router.get(
    "/orders/{order_id}",
    response_model=OrderResponse,
    summary="Read one tenant order",
)
async def get_order(
    order_id: UUID,
    principal: OrderReaders,
    ticketing: TicketingServiceDep,
) -> OrderResponse:
    record = await ticketing.get_order(principal=principal, order_id=order_id)
    return OrderResponse.from_record(record)


@router.post(
    "/orders/{order_id}/cancel",
    response_model=OrderResponse,
    summary="Cancel a pending-payment order and release reserved inventory",
)
async def cancel_order(
    order_id: UUID,
    request: Request,
    principal: OrderCancellers,
    ticketing: TicketingServiceDep,
) -> OrderResponse:
    record = await ticketing.cancel_order(
        principal=principal,
        order_id=order_id,
        client=request_context(request),
    )
    return OrderResponse.from_record(record)
