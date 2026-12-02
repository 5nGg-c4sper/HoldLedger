from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from holdledger.application.errors import ApplicationError
from holdledger.application.identity import IdentityService, RequestContext
from holdledger.application.payments import PaymentService
from holdledger.application.reliability import ReliabilityService
from holdledger.application.ticketing import TicketingService
from holdledger.domain.identity import Permission, Principal
from holdledger.infrastructure.health import HealthService
from holdledger.infrastructure.logging import request_id_context, trace_id_context

_bearer = HTTPBearer(auto_error=False)


def get_health_service(request: Request) -> HealthService:
    return request.app.state.health_service


def get_identity_service(request: Request) -> IdentityService:
    return request.app.state.identity_service


def get_ticketing_service(request: Request) -> TicketingService:
    return request.app.state.ticketing_service


def get_payment_service(request: Request) -> PaymentService:
    return request.app.state.payment_service


def get_reliability_service(request: Request) -> ReliabilityService:
    return request.app.state.reliability_service


async def get_current_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    identity: Annotated[IdentityService, Depends(get_identity_service)],
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise ApplicationError(
            "AUTH_REQUIRED",
            "A valid bearer token is required",
            status_code=401,
        )
    return await identity.authenticate_access(credentials.credentials)


def require_permission(permission: Permission):
    async def permission_dependency(
        principal: Annotated[Principal, Depends(get_current_principal)],
    ) -> Principal:
        if not principal.has_permission(permission):
            raise ApplicationError(
                "FORBIDDEN",
                "Your role does not allow this operation",
                status_code=403,
                details={"required_permission": permission.value},
            )
        return principal

    return permission_dependency


def request_context(request: Request) -> RequestContext:
    return RequestContext(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        request_id=request_id_context.get(),
        trace_id=trace_id_context.get(),
    )


CurrentPrincipal = Annotated[Principal, Depends(get_current_principal)]
IdentityServiceDep = Annotated[IdentityService, Depends(get_identity_service)]
TicketingServiceDep = Annotated[TicketingService, Depends(get_ticketing_service)]
PaymentServiceDep = Annotated[PaymentService, Depends(get_payment_service)]
ReliabilityServiceDep = Annotated[ReliabilityService, Depends(get_reliability_service)]
