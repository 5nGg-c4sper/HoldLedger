from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from holdledger.api.dependencies import get_health_service
from holdledger.api.schemas.health import DependencyHealth, LivenessResponse, ReadinessResponse
from holdledger.infrastructure.health import HealthService

router = APIRouter(prefix="/health", tags=["health"])


@router.get(
    "/live",
    response_model=LivenessResponse,
    summary="Process liveness",
    description="Returns success while the API process can serve requests.",
)
async def liveness(request: Request) -> LivenessResponse:
    settings = request.app.state.settings
    return LivenessResponse(status="ok", service=settings.app_name, version=settings.app_version)


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "description": "At least one required dependency is unavailable",
            "model": ReadinessResponse,
        }
    },
    summary="Dependency readiness",
)
async def readiness(
    response: Response,
    health: Annotated[HealthService, Depends(get_health_service)],
) -> ReadinessResponse:
    report = await health.readiness()
    if report.status != "ready":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status=report.status,
        checks={
            name: DependencyHealth(
                status=check.status,
                latency_ms=check.latency_ms,
                detail=check.detail,
            )
            for name, check in report.checks.items()
        },
    )
