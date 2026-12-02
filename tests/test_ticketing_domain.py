from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from holdledger.application.identity import RequestContext
from holdledger.application.ticketing import TicketingService
from holdledger.domain.ticketing import (
    InventoryBalance,
    OrderLineRequest,
    OrderStatus,
    can_transition,
    ensure_transition,
)


def test_inventory_availability_and_reservation_check() -> None:
    inventory = InventoryBalance(capacity=100, reserved=35, sold=50)

    assert inventory.available == 15
    assert inventory.can_reserve(15)
    assert not inventory.can_reserve(16)
    assert not inventory.can_reserve(0)


def test_order_state_machine_rejects_illegal_transition() -> None:
    assert can_transition(OrderStatus.PENDING_PAYMENT, OrderStatus.PAID)
    assert can_transition(OrderStatus.PENDING_PAYMENT, OrderStatus.CANCELLED)
    assert not can_transition(OrderStatus.CANCELLED, OrderStatus.PAID)

    with pytest.raises(ValueError, match="Invalid order transition"):
        ensure_transition(OrderStatus.CANCELLED, OrderStatus.PAID)


class CapturingStore:
    def __init__(self) -> None:
        self.request_hash = None

    async def create_order(self, **kwargs):
        self.request_hash = kwargs["request_hash"]
        raise RuntimeError("stop after hash")


@pytest.mark.asyncio
async def test_idempotency_hash_is_stable_for_reordered_lines() -> None:
    store = CapturingStore()
    service = TicketingService(store=store)
    first_id, second_id = uuid4(), uuid4()
    now = datetime.now(UTC)
    client = RequestContext(None, None, "request", "trace")
    principal = type("Principal", (), {})()

    with pytest.raises(RuntimeError):
        await service.create_order(
            principal=principal,
            idempotency_key="stable-test-key",
            lines=[
                OrderLineRequest(ticket_type_id=first_id, quantity=1),
                OrderLineRequest(ticket_type_id=second_id, quantity=2),
            ],
            expires_at=now + timedelta(minutes=15),
            client=client,
        )
    first_hash = store.request_hash

    with pytest.raises(RuntimeError):
        await service.create_order(
            principal=principal,
            idempotency_key="stable-test-key",
            lines=[
                OrderLineRequest(ticket_type_id=second_id, quantity=2),
                OrderLineRequest(ticket_type_id=first_id, quantity=1),
            ],
            expires_at=now + timedelta(minutes=15),
            client=client,
        )

    assert store.request_hash == first_hash
