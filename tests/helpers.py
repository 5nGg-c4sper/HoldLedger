from holdledger.infrastructure.health import (
    DependencyStatus,
    HealthService,
    Probe,
    ReadinessReport,
)


class StubProbe(Probe):
    def __init__(self, name: str, status: str = "up") -> None:
        self.name = name
        self._status = status

    async def check(self) -> DependencyStatus:
        return DependencyStatus(status=self._status, latency_ms=1)


class StubHealthService(HealthService):
    def __init__(self, ready: bool = True) -> None:
        self._ready = ready
        super().__init__([])

    async def readiness(self) -> ReadinessReport:
        status = "up" if self._ready else "down"
        return ReadinessReport(
            status="ready" if self._ready else "not_ready",
            checks={
                name: DependencyStatus(status=status, latency_ms=1)
                for name in ("postgres", "redis", "rabbitmq")
            },
        )
