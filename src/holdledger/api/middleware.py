import logging
import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from holdledger.infrastructure.logging import request_id_context, trace_id_context
from holdledger.infrastructure.observability.metrics import record_http_request

logger = logging.getLogger("holdledger.http")

_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_TRACE_PARENT_PATTERN = re.compile(
    r"^00-(?P<trace_id>[0-9a-f]{32})-(?P<span_id>[0-9a-f]{16})-[0-9a-f]{2}$"
)


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = _valid_request_id(request.headers.get("x-request-id")) or str(uuid.uuid4())
        trace_id = _trace_id_from_header(request.headers.get("traceparent")) or uuid.uuid4().hex
        request_token = request_id_context.set(request_id)
        trace_token = trace_id_context.set(trace_id)
        request.state.request_id = request_id
        request.state.trace_id = trace_id
        started = time.perf_counter()

        try:
            response = await call_next(request)
        except Exception:
            elapsed_seconds = time.perf_counter() - started
            route = _route_template(request)
            if route != "/metrics":
                record_http_request(
                    method=request.method,
                    route=route,
                    status_code=500,
                    duration_seconds=elapsed_seconds,
                )
            logger.exception(
                "request_failed",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "route": route,
                },
            )
            raise
        else:
            elapsed_seconds = time.perf_counter() - started
            elapsed_ms = round(elapsed_seconds * 1000, 2)
            route = _route_template(request)
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Trace-ID"] = trace_id
            response.headers["Server-Timing"] = f"app;dur={elapsed_ms}"
            if route != "/metrics":
                record_http_request(
                    method=request.method,
                    route=route,
                    status_code=response.status_code,
                    duration_seconds=elapsed_seconds,
                )
            logger.info(
                "request_completed",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "route": route,
                    "status_code": response.status_code,
                    "duration_ms": elapsed_ms,
                },
            )
            return response
        finally:
            trace_id_context.reset(trace_token)
            request_id_context.reset(request_token)


def _valid_request_id(value: str | None) -> str | None:
    if value and _REQUEST_ID_PATTERN.fullmatch(value):
        return value
    return None


def _trace_id_from_header(value: str | None) -> str | None:
    if not value:
        return None
    match = _TRACE_PARENT_PATTERN.fullmatch(value.strip())
    return match.group("trace_id") if match else None


def _route_template(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    if not isinstance(path, str):
        return "unmatched"
    segments = request.url.path.strip("/").split("/")
    if len(segments) >= 2 and segments[0] == "api" and not path.startswith("/api/"):
        return f"/{segments[0]}/{segments[1]}{path}"
    return path
