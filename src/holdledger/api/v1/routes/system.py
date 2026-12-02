from fastapi import APIRouter, Request

from holdledger.api.schemas.health import SystemInfoResponse

router = APIRouter(prefix="/system", tags=["system"])


@router.get(
    "/info",
    response_model=SystemInfoResponse,
    summary="Build and stage information",
)
async def system_info(request: Request) -> SystemInfoResponse:
    settings = request.app.state.settings
    return SystemInfoResponse(
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        implemented_stage=8,
        stage_name="Release documentation, CI, demo automation and acceptance verification",
    )
