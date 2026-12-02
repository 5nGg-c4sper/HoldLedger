from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request

from holdledger.api.dependencies import (
    PaymentServiceDep,
    TicketingServiceDep,
    request_context,
    require_permission,
)
from holdledger.api.schemas.payment import (
    ExpireOrdersResponse,
    PaymentCallbackResponse,
    SimulatedPaymentResponse,
)
from holdledger.application.errors import ApplicationError
from holdledger.domain.identity import Permission, Principal
from holdledger.infrastructure.observability.metrics import (
    ORDER_EXPIRY_RUNS_TOTAL,
    PAYMENT_CALLBACKS_TOTAL,
)

router = APIRouter(tags=["payments"])

OrderPayers = Annotated[
    Principal,
    Depends(require_permission(Permission.ORDER_PAY)),
]
MaintenanceOperators = Annotated[
    Principal,
    Depends(require_permission(Permission.ORDER_CANCEL)),
]


@router.post(
    "/webhooks/payments/{provider}",
    response_model=PaymentCallbackResponse,
    summary="Accept a signed payment provider callback",
)
async def payment_webhook(
    provider: str,
    request: Request,
    payments: PaymentServiceDep,
    timestamp: Annotated[str, Header(alias="X-Payment-Timestamp")],
    signature: Annotated[str, Header(alias="X-Payment-Signature")],
) -> PaymentCallbackResponse:
    if provider != request.app.state.settings.payment_provider:
        raise ApplicationError(
            "PAYMENT_PROVIDER_NOT_FOUND",
            "Payment provider is not configured",
            status_code=404,
        )
    result = await payments.process_callback(
        raw_body=await request.body(),
        signature=signature,
        timestamp=timestamp,
        client=request_context(request),
    )
    PAYMENT_CALLBACKS_TOTAL.labels(status=result.status.value).inc()
    return PaymentCallbackResponse.from_result(result)


@router.post(
    "/dev/orders/{order_id}/pay",
    response_model=SimulatedPaymentResponse,
    summary="Run the local-only simulated payment callback",
)
async def simulate_payment(
    order_id: UUID,
    request: Request,
    principal: OrderPayers,
    payments: PaymentServiceDep,
) -> SimulatedPaymentResponse:
    result = await payments.simulate_payment(
        principal=principal,
        order_id=order_id,
        client=request_context(request),
    )
    PAYMENT_CALLBACKS_TOTAL.labels(status=result.callback.status.value).inc()
    return SimulatedPaymentResponse.from_simulation(result)


@router.post(
    "/dev/maintenance/expire-orders",
    response_model=ExpireOrdersResponse,
    summary="Trigger the same expired-order release used by Celery",
)
async def expire_orders(
    request: Request,
    principal: MaintenanceOperators,
    ticketing: TicketingServiceDep,
) -> ExpireOrdersResponse:
    if not request.app.state.settings.payment_simulator_enabled:
        raise ApplicationError(
            "DEMO_TOOLS_DISABLED",
            "Development maintenance tools are disabled",
            status_code=404,
        )
    count = await ticketing.expire_pending_orders(
        tenant_id=principal.tenant_id,
        limit=request.app.state.settings.order_expiry_batch_size,
    )
    ORDER_EXPIRY_RUNS_TOTAL.labels(outcome="success").inc()
    return ExpireOrdersResponse(expired_orders=count)
