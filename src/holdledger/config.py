from functools import lru_cache

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="HOLDLEDGER_",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "HoldLedger API"
    app_env: str = Field(default="development", validation_alias="HOLDLEDGER_ENV")
    app_version: str = "1.0.1"
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"
    cors_origins_raw: str = Field(
        default="http://localhost:5173,http://localhost:8080",
        validation_alias="HOLDLEDGER_CORS_ORIGINS",
    )

    database_url: str = Field(
        default=(
            "postgresql+psycopg://holdledger_app:change-me-app-local-only@localhost:5432/holdledger"
        ),
        validation_alias="HOLDLEDGER_APP_DATABASE_URL",
    )
    migration_database_url: str = Field(
        default=("postgresql+psycopg://holdledger:change-me-local-only@localhost:5432/holdledger"),
        validation_alias="HOLDLEDGER_MIGRATION_DATABASE_URL",
    )
    database_app_role: str = "holdledger_app"
    database_app_password: SecretStr = Field(
        default=SecretStr("change-me-app-local-only"),
        validation_alias="HOLDLEDGER_DB_APP_PASSWORD",
    )
    redis_url: str = Field(
        default="redis://localhost:6379/0",
        validation_alias="HOLDLEDGER_REDIS_URL",
    )
    rabbitmq_url: str = Field(
        default="amqp://holdledger:change-me-local-only@localhost:5672/",
        validation_alias="HOLDLEDGER_RABBITMQ_URL",
    )
    dependency_timeout_seconds: float = 2.0

    jwt_secret: SecretStr = Field(
        default=SecretStr("local-development-only-change-this-secret"),
        validation_alias="HOLDLEDGER_JWT_SECRET",
    )
    jwt_issuer: str = "holdledger"
    jwt_audience: str = "holdledger-admin"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    secure_cookies: bool = False
    order_hold_minutes: int = 15
    order_expiry_batch_size: int = 100
    outbox_metrics_port: int = 9102
    payment_provider: str = "mockpay"
    payment_webhook_secret: SecretStr = Field(
        default=SecretStr("local-payment-webhook-secret-change-me"),
        validation_alias="HOLDLEDGER_PAYMENT_WEBHOOK_SECRET",
    )
    payment_webhook_tolerance_seconds: int = 300
    payment_simulator_enabled: bool = True

    bootstrap_tenant_name: str = "HoldLedger Demo"
    bootstrap_tenant_slug: str = "demo"
    bootstrap_organization_name: str = "Headquarters"
    bootstrap_organization_slug: str = "hq"
    bootstrap_admin_email: str = "admin@example.com"
    bootstrap_admin_password: SecretStr = Field(
        default=SecretStr("ChangeMe-Local-123!"),
        validation_alias="HOLDLEDGER_BOOTSTRAP_ADMIN_PASSWORD",
    )
    bootstrap_admin_name: str = "Demo Administrator"

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins_raw.split(",") if origin.strip()]

    @model_validator(mode="after")
    def validate_jwt_secret(self) -> "Settings":
        value = self.jwt_secret.get_secret_value()
        if len(value) < 32:
            raise ValueError("HOLDLEDGER_JWT_SECRET must contain at least 32 characters")
        if (
            self.app_env not in {"development", "local", "test", "browser-test"}
            and value == "local-development-only-change-this-secret"
        ):
            raise ValueError("HOLDLEDGER_JWT_SECRET must be replaced outside local environments")
        if (
            self.app_env not in {"development", "local", "test", "browser-test"}
            and self.payment_simulator_enabled
        ):
            raise ValueError("Payment simulator must be disabled outside local environments")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
