import os
import sys

from holdledger.infrastructure.observability.server import (
    prepare_multiprocess_dir,
    start_metrics_server,
)


def main() -> None:
    multiprocess_dir = os.getenv("PROMETHEUS_MULTIPROC_DIR", "/tmp/holdledger-prometheus")
    os.environ["PROMETHEUS_MULTIPROC_DIR"] = multiprocess_dir
    prepare_multiprocess_dir(multiprocess_dir)
    start_metrics_server(
        int(os.getenv("HOLDLEDGER_METRICS_PORT", "9101")),
        multiprocess=True,
    )

    from holdledger.infrastructure.messaging.celery_app import celery_app

    celery_app.worker_main(["worker", *sys.argv[1:]])


if __name__ == "__main__":
    main()
