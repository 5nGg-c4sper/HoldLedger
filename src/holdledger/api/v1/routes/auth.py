from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Cookie, Request, Response, status
from fastapi.responses import JSONResponse

from holdledger.api.dependencies import (
    CurrentPrincipal,
    IdentityServiceDep,
    request_context,
)
from holdledger.api.errors import error_payload
from holdledger.api.schemas.identity import (
    AuthResponse,
    LoginRequest,
    PrincipalResponse,
)
from holdledger.application.errors import ApplicationError
from holdledger.config import Settings

router = APIRouter(prefix="/auth", tags=["authentication"])

REFRESH_COOKIE = "holdledger_refresh"
REFRESH_COOKIE_PATH = "/api/v1/auth"


@router.post(
    "/login",
    response_model=AuthResponse,
    summary="Authenticate into one tenant",
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    identity: IdentityServiceDep,
) -> AuthResponse:
    result = await identity.login(
        tenant_slug=payload.tenant_slug,
        email=str(payload.email),
        password=payload.password,
        client=request_context(request),
    )
    _set_refresh_cookie(
        response,
        result.refresh_token,
        result.refresh_expires_at,
        request.app.state.settings,
    )
    return AuthResponse(
        access_token=result.access_token,
        expires_at=result.access_expires_at,
        user=PrincipalResponse.from_principal(result.principal),
    )


@router.post(
    "/refresh",
    response_model=AuthResponse,
    summary="Rotate the refresh token and issue a new access token",
)
async def refresh(
    request: Request,
    response: Response,
    identity: IdentityServiceDep,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> AuthResponse | JSONResponse:
    if not refresh_token:
        return _auth_error_response(
            "AUTH_REFRESH_REQUIRED",
            "Refresh session cookie is required",
        )

    try:
        result = await identity.refresh(
            refresh_token=refresh_token,
            client=request_context(request),
        )
    except ApplicationError as exc:
        return _auth_error_response(exc.code, exc.message, details=exc.details)

    _set_refresh_cookie(
        response,
        result.refresh_token,
        result.refresh_expires_at,
        request.app.state.settings,
    )
    return AuthResponse(
        access_token=result.access_token,
        expires_at=result.access_expires_at,
        user=PrincipalResponse.from_principal(result.principal),
    )


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke the current refresh session",
)
async def logout(
    request: Request,
    identity: IdentityServiceDep,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> Response:
    await identity.logout(
        refresh_token=refresh_token,
        client=request_context(request),
    )
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)
    return response


@router.get(
    "/me",
    response_model=PrincipalResponse,
    summary="Describe the authenticated tenant principal",
)
async def me(principal: CurrentPrincipal) -> PrincipalResponse:
    return PrincipalResponse.from_principal(principal)


def _set_refresh_cookie(
    response: Response,
    refresh_token: str,
    expires_at: datetime,
    settings: Settings,
) -> None:
    max_age = max(0, int((expires_at - datetime.now(UTC)).total_seconds()))
    response.set_cookie(
        REFRESH_COOKIE,
        refresh_token,
        max_age=max_age,
        path=REFRESH_COOKIE_PATH,
        secure=settings.secure_cookies,
        httponly=True,
        samesite="lax",
    )


def _auth_error_response(code: str, message: str, details=None) -> JSONResponse:
    response = JSONResponse(
        status_code=status.HTTP_401_UNAUTHORIZED,
        content=error_payload(code, message, details),
        headers={"WWW-Authenticate": "Bearer"},
    )
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)
    return response
