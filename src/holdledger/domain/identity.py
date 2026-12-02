from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID


class TenantStatus(StrEnum):
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"


class MembershipStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class MembershipRole(StrEnum):
    TENANT_ADMIN = "TENANT_ADMIN"
    OPERATOR = "OPERATOR"
    SUPPORT = "SUPPORT"
    VIEWER = "VIEWER"


class Permission(StrEnum):
    TENANT_READ = "tenant.read"
    ORGANIZATION_READ = "organization.read"
    ORGANIZATION_MANAGE = "organization.manage"
    MEMBERSHIP_READ = "membership.read"
    MEMBERSHIP_MANAGE = "membership.manage"
    AUDIT_READ = "audit.read"
    CATALOG_READ = "catalog.read"
    CATALOG_MANAGE = "catalog.manage"
    INVENTORY_READ = "inventory.read"
    ORDER_CREATE = "order.create"
    ORDER_PAY = "order.pay"
    ORDER_REFUND = "order.refund"
    ORDER_READ = "order.read"
    ORDER_CANCEL = "order.cancel"
    NOTIFICATION_READ = "notification.read"
    OUTBOX_READ = "outbox.read"


ROLE_PERMISSIONS: dict[MembershipRole, frozenset[Permission]] = {
    MembershipRole.TENANT_ADMIN: frozenset(Permission),
    MembershipRole.OPERATOR: frozenset(
        {
            Permission.TENANT_READ,
            Permission.ORGANIZATION_READ,
            Permission.MEMBERSHIP_READ,
            Permission.CATALOG_READ,
            Permission.CATALOG_MANAGE,
            Permission.INVENTORY_READ,
            Permission.ORDER_CREATE,
            Permission.ORDER_PAY,
            Permission.ORDER_REFUND,
            Permission.ORDER_READ,
            Permission.NOTIFICATION_READ,
            Permission.OUTBOX_READ,
            Permission.ORDER_CANCEL,
        }
    ),
    MembershipRole.SUPPORT: frozenset(
        {
            Permission.TENANT_READ,
            Permission.ORGANIZATION_READ,
            Permission.MEMBERSHIP_READ,
            Permission.AUDIT_READ,
            Permission.CATALOG_READ,
            Permission.INVENTORY_READ,
            Permission.ORDER_READ,
            Permission.NOTIFICATION_READ,
            Permission.OUTBOX_READ,
        }
    ),
    MembershipRole.VIEWER: frozenset(
        {
            Permission.TENANT_READ,
            Permission.ORGANIZATION_READ,
            Permission.CATALOG_READ,
            Permission.INVENTORY_READ,
            Permission.ORDER_READ,
        }
    ),
}


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: UUID
    email: str
    display_name: str
    tenant_id: UUID
    tenant_slug: str
    tenant_name: str
    membership_id: UUID
    organization_id: UUID | None
    organization_name: str | None
    role: MembershipRole
    membership_version: int
    permissions: frozenset[Permission]

    def has_permission(self, permission: Permission) -> bool:
        return permission in self.permissions
