import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from holdledger.application.errors import ApplicationError
from holdledger.application.identity import RequestContext
from holdledger.config import Settings
from holdledger.domain.identity import Principal


class CallbackStatus(StrEnum):
    PROCESSED = "PROCESSED"
    DUPLICATE = "DUPLICATE"
    REJECTED = "REJECTED"


@dataclass(frozen=True, slots=True)
class SimulatedPaymentSeed:
    tenant_id: UUID
    order_id: UUID
    order_no: str
    payment_id: UUID
    event_id: str
    amount_minor: int
    currency: str


@dataclass(frozen=True, slots=True)
class PaymentCallbackResult:
    status: CallbackStatus
    order_id: UUID
    order_status: str
    reason: str


@dataclass(frozen=True, slots=True)
class SimulatedPaymentResult:
    callback: PaymentCallbackResult
    callback_body: str
    signature: str
    timestamp: str


class PaymentStore(Protocol):
    async def prepare_simulated_payment(
        self,
        *,
        tenant_id: UUID,
        order_id: UUID,
    ) -> SimulatedPaymentSeed: ...

    async def process_payment_callback(
        self,
        *,
        payload: dict,
        payload_hash: str,
        client: RequestContext,
    ) -> PaymentCallbackResult: ...


class PaymentService:
    def __init__(self, *, store: PaymentStore, settings: Settings) -> None:
        self._store = store
        self._settings = settings
        self._secret = settings.payment_webhook_secret.get_secret_value().encode()

    async def simulate_payment(
        self,
        *,
        principal: Principal,
        order_id: UUID,
        client: RequestContext,
    ) -> SimulatedPaymentResult:
        if not self._settings.payment_simulator_enabled:
            raise ApplicationError(
                "PAYMENT_SIMULATOR_DISABLED",
                "Payment simulator is disabled",
                status_code=404,
            )
        seed = await self._store.prepare_simulated_payment(
            tenant_id=principal.tenant_id,
            order_id=order_id,
        )
        timestamp = str(int(time.time()))
        payload = {
            "provider": self._settings.payment_provider,
            "event_id": seed.event_id,
            "event_type": "payment.succeeded",
            "tenant_id": str(seed.tenant_id),
            "order_id": str(seed.order_id),
            "order_no": seed.order_no,
            "payment_id": str(seed.payment_id),
            "amount_minor": seed.amount_minor,
            "currency": seed.currency,
            "status": "SUCCEEDED",
        }
        raw_body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        signature = self._sign(raw_body, timestamp)
        result = await self.process_callback(
            raw_body=raw_body.encode(),
            signature=signature,
            timestamp=timestamp,
            client=client,
        )
        return SimulatedPaymentResult(
            callback=result,
            callback_body=raw_body,
            signature=signature,
            timestamp=timestamp,
        )

    async def process_callback(
        self,
        *,
        raw_body: bytes,
        signature: str,
        timestamp: str,
        client: RequestContext,
    ) -> PaymentCallbackResult:
        self._verify_signature(raw_body, signature, timestamp)
        try:
            payload = json.loads(raw_body)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ApplicationError(
                "PAYMENT_PAYLOAD_INVALID",
                "Payment callback payload is not valid JSON",
                status_code=400,
            ) from exc
        required = {
            "provider",
            "event_id",
            "event_type",
            "tenant_id",
            "order_id",
            "order_no",
            "payment_id",
            "amount_minor",
            "currency",
            "status",
        }
        if not required.issubset(payload):
            raise ApplicationError(
                "PAYMENT_PAYLOAD_INVALID",
                "Payment callback payload is missing required fields",
                status_code=400,
            )
        if payload["provider"] != self._settings.payment_provider:
            raise ApplicationError(
                "PAYMENT_PROVIDER_MISMATCH",
                "Payment provider does not match",
                status_code=400,
            )
        if payload["event_type"] != "payment.succeeded" or payload["status"] != "SUCCEEDED":
            raise ApplicationError(
                "PAYMENT_EVENT_UNSUPPORTED",
                "Payment event is not supported",
                status_code=422,
            )
        payload_hash = hashlib.sha256(raw_body).hexdigest()
        return await self._store.process_payment_callback(
            payload=payload,
            payload_hash=payload_hash,
            client=client,
        )

    def _verify_signature(self, raw_body: bytes, signature: str, timestamp: str) -> None:
        try:
            event_time = int(timestamp)
        except ValueError as exc:
            raise ApplicationError(
                "PAYMENT_SIGNATURE_INVALID",
                "Payment signature timestamp is invalid",
                status_code=401,
            ) from exc
        now = datetime.now(UTC).timestamp()
        if abs(now - event_time) > self._settings.payment_webhook_tolerance_seconds:
            raise ApplicationError(
                "PAYMENT_SIGNATURE_EXPIRED",
                "Payment signature timestamp is outside the allowed window",
                status_code=401,
            )
        signed = timestamp.encode() + b"." + raw_body
        expected = hmac.new(self._secret, signed, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise ApplicationError(
                "PAYMENT_SIGNATURE_INVALID",
                "Payment callback signature is invalid",
                status_code=401,
            )

    def _sign(self, raw_body: str, timestamp: str) -> str:
        return hmac.new(
            self._secret,
            timestamp.encode() + b"." + raw_body.encode(),
            hashlib.sha256,
        ).hexdigest()
