from typing import Literal

from pydantic import BaseModel


class DependencyHealth(BaseModel):
    status: Literal["up", "down"]
    latency_ms: int
    detail: str | None = None


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, DependencyHealth]


class LivenessResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str


class SystemInfoResponse(BaseModel):
    service: str
    version: str
    environment: str
    implemented_stage: int
    stage_name: str
