from uuid import UUID

from pydantic import BaseModel

from holdledger.application.payments import (
    CallbackStatus,
    PaymentCallbackResult,
    SimulatedPaymentResult,
)


class PaymentCallbackResponse(BaseModel):
    status: CallbackStatus
    order_id: UUID
    order_status: str
    reason: str

    @classmethod
    def from_result(cls, result: PaymentCallbackResult) -> "PaymentCallbackResponse":
        return cls(
            status=result.status,
            order_id=result.order_id,
            order_status=result.order_status,
            reason=result.reason,
        )


class SimulatedPaymentResponse(PaymentCallbackResponse):
    callback_body: str
    signature: str
    timestamp: str

    @classmethod
    def from_simulation(cls, result: SimulatedPaymentResult) -> "SimulatedPaymentResponse":
        callback = result.callback
        return cls(
            status=callback.status,
            order_id=callback.order_id,
            order_status=callback.order_status,
            reason=callback.reason,
            callback_body=result.callback_body,
            signature=result.signature,
            timestamp=result.timestamp,
        )


class ExpireOrdersResponse(BaseModel):
    expired_orders: int
