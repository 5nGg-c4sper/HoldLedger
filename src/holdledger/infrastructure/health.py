import asyncio
from dataclasses import dataclass
from typing import Literal, Protocol

import aio_pika
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from holdledger.config import Settings


@dataclass(slots=True, frozen=True)
class DependencyStatus:
    status: Literal["up", "down"]
    latency_ms: int
    detail: str | None = None


@dataclass(slots=True, frozen=True)
class ReadinessReport:
    status: Literal["ready", "not_ready"]
    checks: dict[str, DependencyStatus]


class Probe(Protocol):
    name: str

    async def check(self) -> DependencyStatus: ...


class DatabaseProbe:
    name = "postgres"

    def __init__(self, engine: AsyncEngine, timeout_seconds: float) -> None:
        self._engine = engine
        self._timeout = timeout_seconds

    async def check(self) -> DependencyStatus:
        async def execute() -> None:
            async with self._engine.connect() as connection:
                await connection.execute(text("SELECT 1"))

        return await _timed_check(execute, self._timeout)


class RedisProbe:
    name = "redis"

    def __init__(self, client: Redis, timeout_seconds: float) -> None:
        self._client = client
        self._timeout = timeout_seconds

    async def check(self) -> DependencyStatus:
        return await _timed_check(self._client.ping, self._timeout)


class RabbitMQProbe:
    name = "rabbitmq"

    def __init__(self, url: str, timeout_seconds: float) -> None:
        self._url = url
        self._timeout = timeout_seconds

    async def check(self) -> DependencyStatus:
        async def connect_and_close() -> None:
            connection = await aio_pika.connect(self._url, timeout=self._timeout)
            await connection.close()

        return await _timed_check(connect_and_close, self._timeout)


class HealthService:
    def __init__(self, probes: list[Probe]) -> None:
        self._probes = probes

    async def readiness(self) -> ReadinessReport:
        results = await asyncio.gather(
            *(probe.check() for probe in self._probes),
            return_exceptions=True,
        )
        checks: dict[str, DependencyStatus] = {}
        for probe, result in zip(self._probes, results, strict=True):
            if isinstance(result, BaseException):
                checks[probe.name] = DependencyStatus(
                    status="down", latency_ms=0, detail="probe_error"
                )
            else:
                checks[probe.name] = result

        overall = all(check.status == "up" for check in checks.values())
        return ReadinessReport(status="ready" if overall else "not_ready", checks=checks)


def build_health_service(
    settings: Settings,
    engine: AsyncEngine,
    redis: Redis,
) -> HealthService:
    return HealthService(
        [
            DatabaseProbe(engine, settings.dependency_timeout_seconds),
            RedisProbe(redis, settings.dependency_timeout_seconds),
            RabbitMQProbe(settings.rabbitmq_url, settings.dependency_timeout_seconds),
        ]
    )


async def _timed_check(operation, timeout_seconds: float) -> DependencyStatus:
    started = asyncio.get_running_loop().time()
    try:
        await asyncio.wait_for(operation(), timeout=timeout_seconds)
    except TimeoutError:
        return DependencyStatus(
            status="down",
            latency_ms=int(timeout_seconds * 1000),
            detail="timeout",
        )
    except Exception:
        elapsed = int((asyncio.get_running_loop().time() - started) * 1000)
        return DependencyStatus(status="down", latency_ms=elapsed, detail="connection_failed")

    elapsed = int((asyncio.get_running_loop().time() - started) * 1000)
    return DependencyStatus(status="up", latency_ms=elapsed)
