import os
from pathlib import Path

from prometheus_client import CollectorRegistry, start_http_server
from prometheus_client.multiprocess import MultiProcessCollector


def prepare_multiprocess_dir(path: str) -> None:
    directory = Path(path)
    directory.mkdir(parents=True, exist_ok=True)
    for metric_file in directory.glob("*.db"):
        metric_file.unlink()


def start_metrics_server(
    port: int,
    *,
    address: str = "0.0.0.0",
    multiprocess: bool = False,
) -> None:
    if multiprocess:
        registry = CollectorRegistry()
        directory = os.getenv("PROMETHEUS_MULTIPROC_DIR")
        if not directory:
            raise RuntimeError("PROMETHEUS_MULTIPROC_DIR is required for multiprocess metrics")
        MultiProcessCollector(registry, path=directory)
        start_http_server(port, addr=address, registry=registry)
        return
    start_http_server(port, addr=address)
