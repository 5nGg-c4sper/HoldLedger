import asyncio
import logging
import re

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from holdledger.config import Settings
from holdledger.infrastructure.logging import configure_logging

logger = logging.getLogger(__name__)

_IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def _quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


async def provision(settings: Settings) -> None:
    role = settings.database_app_role
    if not _IDENTIFIER.fullmatch(role):
        raise ValueError("Invalid PostgreSQL application role name")

    password = settings.database_app_password.get_secret_value().replace("'", "''")
    engine = create_async_engine(settings.migration_database_url)
    try:
        async with engine.begin() as connection:
            current_user = await connection.scalar(text("SELECT current_user"))
            owner = _quote_identifier(str(current_user))
            role_exists = await connection.scalar(
                text("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :role)"),
                {"role": role},
            )
            if role_exists:
                await connection.execute(
                    text(
                        f"ALTER ROLE {role} WITH LOGIN NOSUPERUSER NOBYPASSRLS "
                        f"NOCREATEDB NOCREATEROLE PASSWORD '{password}'"
                    )
                )
            else:
                await connection.execute(
                    text(
                        f"CREATE ROLE {role} WITH LOGIN NOSUPERUSER NOBYPASSRLS "
                        f"NOCREATEDB NOCREATEROLE PASSWORD '{password}'"
                    )
                )

            database = await connection.scalar(text("SELECT current_database()"))
            database_identifier = _quote_identifier(str(database))
            await connection.execute(
                text(f"GRANT CONNECT ON DATABASE {database_identifier} TO {role}")
            )
            await connection.execute(text(f"GRANT USAGE ON SCHEMA public TO {role}"))
            await connection.execute(text(f"GRANT USAGE ON SCHEMA app TO {role}"))
            await connection.execute(
                text(
                    f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {role}"
                )
            )
            await connection.execute(
                text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}")
            )
            await connection.execute(
                text(f"GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA app TO {role}")
            )
            for schema in ("public", "app"):
                await connection.execute(
                    text(
                        f"ALTER DEFAULT PRIVILEGES FOR ROLE {owner} "
                        f"IN SCHEMA {schema} "
                        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {role}"
                    )
                )
                await connection.execute(
                    text(
                        f"ALTER DEFAULT PRIVILEGES FOR ROLE {owner} "
                        f"IN SCHEMA {schema} GRANT USAGE, SELECT ON SEQUENCES TO {role}"
                    )
                )
                await connection.execute(
                    text(
                        f"ALTER DEFAULT PRIVILEGES FOR ROLE {owner} "
                        f"IN SCHEMA {schema} GRANT EXECUTE ON FUNCTIONS TO {role}"
                    )
                )

            logger.info(
                "database_role_provisioned",
                extra={"application_role": role, "owner_role": current_user},
            )
    finally:
        await engine.dispose()


def main() -> None:
    settings = Settings()
    configure_logging(
        settings.log_level,
        service="holdledger-database-roles",
        environment=settings.app_env,
    )
    asyncio.run(provision(settings))


if __name__ == "__main__":
    main()
