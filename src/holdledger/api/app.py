import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from redis.asyncio import Redis
from starlette.responses import Response

from holdledger.api.errors import install_exception_handlers
from holdledger.api.middleware import RequestContextMiddleware
from holdledger.api.schemas.health import LivenessResponse
from holdledger.api.v1.router import api_router
from holdledger.api.v1.routes.health import router as health_router
from holdledger.application.identity import IdentityService
from holdledger.application.payments import PaymentService
from holdledger.application.reliability import ReliabilityService
from holdledger.application.ticketing import TicketingService
from holdledger.config import Settings, get_settings
from holdledger.infrastructure.db.engine import create_database_engine
from holdledger.infrastructure.db.identity_store import SqlIdentityStore
from holdledger.infrastructure.db.payment_store import SqlPaymentStore
from holdledger.infrastructure.db.reliability_store import SqlReliabilityStore
from holdledger.infrastructure.db.ticketing_store import SqlTicketingStore
from holdledger.infrastructure.health import HealthService, build_health_service
from holdledger.infrastructure.logging import configure_logging
from holdledger.infrastructure.security.passwords import PasswordHasher
from holdledger.infrastructure.security.tokens import TokenService

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    health_service: HealthService | None = None,
    identity_service: IdentityService | None = None,
) -> FastAPI:
    app_settings = settings or get_settings()
    configure_logging(
        app_settings.log_level,
        service=app_settings.app_name,
        environment=app_settings.app_env,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = None
        redis_client = None
        if health_service is None or identity_service is None:
            engine = create_database_engine(app_settings)
        if health_service is None:
            assert engine is not None
            redis_client = Redis.from_url(app_settings.redis_url, decode_responses=True)
            app.state.health_service = build_health_service(app_settings, engine, redis_client)
        else:
            app.state.health_service = health_service
        if identity_service is None:
            assert engine is not None
            app.state.identity_service = IdentityService(
                store=SqlIdentityStore(engine),
                token_service=TokenService(app_settings),
                password_hasher=PasswordHasher(),
                settings=app_settings,
            )
        else:
            app.state.identity_service = identity_service
        if engine is not None:
            app.state.ticketing_service = TicketingService(
                store=SqlTicketingStore(engine),
            )
            app.state.payment_service = PaymentService(
                store=SqlPaymentStore(engine, provider=app_settings.payment_provider),
                settings=app_settings,
            )
            app.state.reliability_service = ReliabilityService(
                store=SqlReliabilityStore(engine),
            )
        else:
            app.state.ticketing_service = None
            app.state.payment_service = None
            app.state.reliability_service = None

        logger.info(
            "application_started",
            extra={"environment": app_settings.app_env, "version": app_settings.app_version},
        )
        try:
            yield
        finally:
            if redis_client is not None:
                await redis_client.aclose()
            if engine is not None:
                await engine.dispose()
            logger.info("application_stopped")

    app = FastAPI(
        title="HoldLedger API",
        summary="Multi-tenant booking and ticketing transaction backend",
        description=(
            "HoldLedger demonstrates tenant isolation, atomic inventory reservation, "
            "idempotent payments, transactional outbox and observable asynchronous workflows."
        ),
        version=app_settings.app_version,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
        openapi_tags=[
            {"name": "health", "description": "Liveness and dependency readiness"},
            {"name": "system", "description": "Build and deployment metadata"},
            {"name": "authentication", "description": "Login, refresh rotation and identity"},
            {
                "name": "tenant administration",
                "description": "Organization, membership and audit administration",
            },
            {
                "name": "catalog and orders",
                "description": "Ticket catalog, inventory-backed orders and cancellation",
            },
            {
                "name": "payments",
                "description": "Signed mock-payment callbacks and local simulator",
            },
            {
                "name": "reliability",
                "description": "Refunds, notifications and transactional outbox",
            },
        ],
    )
    app.state.settings = app_settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "X-Trace-ID", "Server-Timing"],
    )
    app.add_middleware(RequestContextMiddleware)
    install_exception_handlers(app)
    app.include_router(health_router)
    app.include_router(api_router, prefix=app_settings.api_prefix)

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(
            content=generate_latest(),
            headers={"Content-Type": CONTENT_TYPE_LATEST},
        )

    @app.get("/", response_model=LivenessResponse, include_in_schema=False)
    async def root() -> LivenessResponse:
        return LivenessResponse(
            status="ok",
            service=app_settings.app_name,
            version=app_settings.app_version,
        )

    return app
