from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class OrderStatus(StrEnum):
    PENDING_PAYMENT = "PENDING_PAYMENT"
    PAID = "PAID"
    CANCELLED = "CANCELLED"
    REFUNDING = "REFUNDING"
    REFUNDED = "REFUNDED"


class InventoryMovementType(StrEnum):
    RESERVE = "RESERVE"
    CONFIRM_SALE = "CONFIRM_SALE"
    RELEASE = "RELEASE"


class CatalogStatus(StrEnum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    ARCHIVED = "ARCHIVED"


ORDER_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.PENDING_PAYMENT: frozenset(
        {
            OrderStatus.PAID,
            OrderStatus.CANCELLED,
        }
    ),
    OrderStatus.PAID: frozenset({OrderStatus.REFUNDING}),
    OrderStatus.CANCELLED: frozenset(),
    OrderStatus.REFUNDING: frozenset({OrderStatus.REFUNDED}),
    OrderStatus.REFUNDED: frozenset(),
}


def can_transition(current: OrderStatus, target: OrderStatus) -> bool:
    return target in ORDER_TRANSITIONS[current]


def ensure_transition(current: OrderStatus, target: OrderStatus) -> None:
    if not can_transition(current, target):
        raise ValueError(f"Invalid order transition: {current} -> {target}")


@dataclass(frozen=True, slots=True)
class InventoryBalance:
    capacity: int
    reserved: int
    sold: int

    @property
    def available(self) -> int:
        return self.capacity - self.reserved - self.sold

    def can_reserve(self, quantity: int) -> bool:
        return quantity > 0 and self.available >= quantity


@dataclass(frozen=True, slots=True)
class OrderLineRequest:
    ticket_type_id: UUID
    quantity: int


@dataclass(frozen=True, slots=True)
class OrderItemSnapshot:
    ticket_type_id: UUID
    ticket_name: str
    session_id: UUID
    session_starts_at: datetime
    quantity: int
    unit_price_minor: int
    subtotal_minor: int
