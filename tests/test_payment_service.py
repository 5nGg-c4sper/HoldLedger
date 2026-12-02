import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from holdledger.application.errors import ApplicationError
from holdledger.application.identity import RequestContext
from holdledger.application.payments import (
    CallbackStatus,
    PaymentCallbackResult,
    PaymentService,
    SimulatedPaymentSeed,
)
from holdledger.config import Settings

CLIENT = RequestContext(None, "pytest", "request", "trace")


class FakePaymentStore:
    def __init__(self) -> None:
        self.seed = SimulatedPaymentSeed(
            tenant_id=uuid4(),
            order_id=uuid4(),
            order_no="HL-TEST-001",
            payment_id=uuid4(),
            event_id="evt-test-001",
            amount_minor=12_800,
            currency="CNY",
        )
        self.payload = None

    async def prepare_simulated_payment(self, **kwargs):
        return self.seed

    async def process_payment_callback(self, *, payload, payload_hash, client):
        self.payload = payload
        return PaymentCallbackResult(
            status=CallbackStatus.PROCESSED,
            order_id=self.seed.order_id,
            order_status="PAID",
            reason="PAID",
        )


def make_service() -> tuple[PaymentService, FakePaymentStore, Settings]:
    settings = Settings(_env_file=None, HOLDLEDGER_ENV="test")
    store = FakePaymentStore()
    return PaymentService(store=store, settings=settings), store, settings


@pytest.mark.asyncio
async def test_simulated_payment_uses_signed_callback_pipeline() -> None:
    service, store, _ = make_service()
    principal = type(
        "Principal",
        (),
        {"tenant_id": store.seed.tenant_id, "user_id": uuid4()},
    )()

    result = await service.simulate_payment(
        principal=principal,
        order_id=store.seed.order_id,
        client=CLIENT,
    )

    assert result.callback.status == CallbackStatus.PROCESSED
    assert store.payload is not None
    assert store.payload["amount_minor"] == 12_800
    assert store.payload["event_id"] == "evt-test-001"


@pytest.mark.asyncio
async def test_payment_callback_rejects_modified_signature() -> None:
    service, store, _ = make_service()
    timestamp = str(int(time.time()))
    payload = json.dumps(
        {
            "provider": "mockpay",
            "event_id": "evt-test-002",
            "event_type": "payment.succeeded",
            "tenant_id": str(store.seed.tenant_id),
            "order_id": str(store.seed.order_id),
            "order_no": store.seed.order_no,
            "payment_id": str(store.seed.payment_id),
            "amount_minor": 12_800,
            "currency": "CNY",
            "status": "SUCCEEDED",
        },
        sort_keys=True,
        separators=(",", ":"),
    )

    with pytest.raises(ApplicationError) as exc_info:
        await service.process_callback(
            raw_body=payload.encode(),
            signature="0" * 64,
            timestamp=timestamp,
            client=CLIENT,
        )

    assert exc_info.value.code == "PAYMENT_SIGNATURE_INVALID"


@pytest.mark.asyncio
async def test_payment_callback_rejects_stale_timestamp() -> None:
    service, _, _ = make_service()
    stale = str(int((datetime.now(UTC) - timedelta(minutes=10)).timestamp()))

    with pytest.raises(ApplicationError) as exc_info:
        await service.process_callback(
            raw_body=b"{}",
            signature="0" * 64,
            timestamp=stale,
            client=CLIENT,
        )

    assert exc_info.value.code == "PAYMENT_SIGNATURE_EXPIRED"


def test_reference_signature_formula_is_deterministic() -> None:
    secret = b"local-payment-webhook-secret-change-me"
    timestamp = "1700000000"
    body = b'{"event_id":"evt"}'

    signature = hmac.new(
        secret,
        timestamp.encode() + b"." + body,
        hashlib.sha256,
    ).hexdigest()

    assert len(signature) == 64
    assert (
        signature
        == hmac.new(
            secret,
            b'1700000000.{"event_id":"evt"}',
            hashlib.sha256,
        ).hexdigest()
    )
