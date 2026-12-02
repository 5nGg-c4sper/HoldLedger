import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_DATABASE_URL = os.getenv("HOLDLEDGER_TEST_DATABASE_URL")


@pytest.mark.integration
@pytest.mark.skipif(not TEST_DATABASE_URL, reason="HOLDLEDGER_TEST_DATABASE_URL is not set")
async def test_postgres_rls_hides_other_tenant_rows() -> None:
    engine = create_async_engine(str(TEST_DATABASE_URL))
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    tenant_a = uuid4()
    tenant_b = uuid4()
    suffix = uuid4().hex[:8]
    try:
        async with sessions() as session:
            async with session.begin():
                await session.execute(
                    text(
                        "INSERT INTO tenants (id, name, slug) "
                        "VALUES (:a, 'Tenant A', :slug_a), (:b, 'Tenant B', :slug_b)"
                    ),
                    {
                        "a": tenant_a,
                        "b": tenant_b,
                        "slug_a": f"a-{suffix}",
                        "slug_b": f"b-{suffix}",
                    },
                )
                await session.execute(
                    text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
                    {"tenant_id": str(tenant_a)},
                )
                await session.execute(
                    text(
                        "INSERT INTO organizations (id, tenant_id, name, slug) "
                        "VALUES (:id, :tenant_id, 'Tenant A Org', 'hq')"
                    ),
                    {"id": uuid4(), "tenant_id": tenant_a},
                )
                with pytest.raises(DBAPIError):
                    await session.execute(
                        text(
                            "INSERT INTO organizations (id, tenant_id, name, slug) "
                            "VALUES (:id, :tenant_id, 'Cross Tenant', 'cross')"
                        ),
                        {"id": uuid4(), "tenant_id": tenant_b},
                    )
    finally:
        async with sessions() as session:
            async with session.begin():
                await session.execute(
                    text("DELETE FROM tenants WHERE id IN (:a, :b)"),
                    {"a": tenant_a, "b": tenant_b},
                )
        await engine.dispose()
