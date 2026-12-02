import asyncio
import logging
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from holdledger.config import Settings
from holdledger.infrastructure.db.engine import create_database_engine
from holdledger.infrastructure.db.models import (
    AuditLog,
    Event,
    EventSession,
    Inventory,
    Membership,
    Organization,
    Tenant,
    TicketType,
    User,
    Venue,
)
from holdledger.infrastructure.logging import configure_logging
from holdledger.infrastructure.security.passwords import PasswordHasher

logger = logging.getLogger(__name__)


async def seed(settings: Settings) -> None:
    engine = create_database_engine(settings)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with sessions() as session:
            async with session.begin():
                tenant = await session.scalar(
                    select(Tenant).where(Tenant.slug == settings.bootstrap_tenant_slug)
                )
                if tenant is None:
                    tenant = Tenant(
                        name=settings.bootstrap_tenant_name,
                        slug=settings.bootstrap_tenant_slug,
                    )
                    session.add(tenant)
                    await session.flush()

                await session.execute(
                    text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
                    {"tenant_id": str(tenant.id)},
                )

                organization = await session.scalar(
                    select(Organization).where(
                        Organization.tenant_id == tenant.id,
                        Organization.slug == settings.bootstrap_organization_slug,
                    )
                )
                if organization is None:
                    organization = Organization(
                        tenant_id=tenant.id,
                        name=settings.bootstrap_organization_name,
                        slug=settings.bootstrap_organization_slug,
                    )
                    session.add(organization)
                    await session.flush()

                admin = await session.scalar(
                    select(User).where(User.email == settings.bootstrap_admin_email.lower())
                )
                if admin is None:
                    admin = User(
                        email=settings.bootstrap_admin_email.lower(),
                        display_name=settings.bootstrap_admin_name,
                        password_hash=PasswordHasher().hash(
                            settings.bootstrap_admin_password.get_secret_value()
                        ),
                    )
                    session.add(admin)
                    await session.flush()

                membership = await session.scalar(
                    select(Membership).where(
                        Membership.tenant_id == tenant.id,
                        Membership.user_id == admin.id,
                    )
                )
                if membership is None:
                    membership = Membership(
                        id=uuid4(),
                        tenant_id=tenant.id,
                        organization_id=organization.id,
                        user_id=admin.id,
                        role="TENANT_ADMIN",
                    )
                    session.add(membership)
                    await session.flush()
                    session.add(
                        AuditLog(
                            tenant_id=tenant.id,
                            actor_user_id=admin.id,
                            action="BOOTSTRAP_ADMIN_CREATE",
                            resource_type="membership",
                            resource_id=membership.id,
                            outcome="SUCCESS",
                            details={"tenant_slug": tenant.slug, "email": admin.email},
                        )
                    )

                venue = await session.scalar(
                    select(Venue).where(
                        Venue.tenant_id == tenant.id,
                        Venue.organization_id == organization.id,
                        Venue.name == "HoldLedger Hall",
                    )
                )
                if venue is None:
                    venue = Venue(
                        tenant_id=tenant.id,
                        organization_id=organization.id,
                        name="HoldLedger Hall",
                        timezone="Asia/Shanghai",
                        capacity=300,
                    )
                    session.add(venue)
                    await session.flush()

                event = await session.scalar(
                    select(Event).where(
                        Event.tenant_id == tenant.id,
                        Event.slug == "night-signals",
                    )
                )
                if event is None:
                    event = Event(
                        tenant_id=tenant.id,
                        organization_id=organization.id,
                        venue_id=venue.id,
                        title="Night Signals",
                        slug="night-signals",
                        description="A live electronic music performance.",
                        status="PUBLISHED",
                    )
                    session.add(event)
                    await session.flush()

                event_session = await session.scalar(
                    select(EventSession)
                    .where(
                        EventSession.tenant_id == tenant.id,
                        EventSession.event_id == event.id,
                    )
                    .order_by(EventSession.starts_at)
                    .limit(1)
                )
                if event_session is None:
                    starts_at = datetime.now(UTC) + timedelta(days=30)
                    event_session = EventSession(
                        tenant_id=tenant.id,
                        event_id=event.id,
                        starts_at=starts_at,
                        ends_at=starts_at + timedelta(hours=2),
                        sales_start_at=datetime.now(UTC) - timedelta(days=1),
                        sales_end_at=starts_at - timedelta(hours=1),
                        status="SCHEDULED",
                    )
                    session.add(event_session)
                    await session.flush()

                for name, price, capacity in (
                    ("Early Bird", 12_800, 40),
                    ("Standard", 16_800, 120),
                ):
                    ticket_type = await session.scalar(
                        select(TicketType).where(
                            TicketType.tenant_id == tenant.id,
                            TicketType.session_id == event_session.id,
                            TicketType.name == name,
                        )
                    )
                    if ticket_type is None:
                        ticket_type = TicketType(
                            tenant_id=tenant.id,
                            session_id=event_session.id,
                            name=name,
                            price_minor=price,
                            currency="CNY",
                        )
                        session.add(ticket_type)
                        await session.flush()
                    inventory = await session.scalar(
                        select(Inventory).where(
                            Inventory.tenant_id == tenant.id,
                            Inventory.ticket_type_id == ticket_type.id,
                        )
                    )
                    if inventory is None:
                        session.add(
                            Inventory(
                                tenant_id=tenant.id,
                                ticket_type_id=ticket_type.id,
                                capacity=capacity,
                            )
                        )

                logger.info(
                    "bootstrap_completed",
                    extra={
                        "tenant_slug": tenant.slug,
                        "organization_slug": organization.slug,
                        "admin_email": admin.email,
                    },
                )
    finally:
        await engine.dispose()


def main() -> None:
    settings = Settings()
    configure_logging(
        settings.log_level,
        service="holdledger-seed",
        environment=settings.app_env,
    )
    asyncio.run(seed(settings))


if __name__ == "__main__":
    main()
