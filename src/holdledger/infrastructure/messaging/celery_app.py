import os

from celery import Celery
from celery.signals import after_setup_logger, after_setup_task_logger
from kombu import Exchange, Queue

from holdledger.infrastructure.logging import configure_logging

event_exchange = Exchange("holdledger.events", type="direct", durable=True)
dead_exchange = Exchange("holdledger.dlx", type="direct", durable=True)

task_queues = (
    Queue("holdledger.default", event_exchange, routing_key="default"),
    Queue(
        "holdledger.notifications",
        event_exchange,
        routing_key="notifications",
        queue_arguments={
            "x-dead-letter-exchange": "holdledger.dlx",
            "x-dead-letter-routing-key": "dead",
        },
    ),
    Queue(
        "holdledger.refunds",
        event_exchange,
        routing_key="refunds",
        queue_arguments={
            "x-dead-letter-exchange": "holdledger.dlx",
            "x-dead-letter-routing-key": "dead",
        },
    ),
    Queue("holdledger.dead", dead_exchange, routing_key="dead"),
)

celery_app = Celery(
    "holdledger",
    broker=os.getenv(
        "HOLDLEDGER_RABBITMQ_URL",
        "amqp://holdledger:change-me-local-only@localhost:5672/",
    ),
)

celery_app.conf.update(
    accept_content=["json"],
    task_serializer="json",
    result_serializer="json",
    task_default_queue="holdledger.default",
    task_default_exchange="holdledger.events",
    task_default_exchange_type="direct",
    task_default_routing_key="default",
    task_queues=task_queues,
    task_routes={
        "holdledger.notifications.send": {
            "queue": "holdledger.notifications",
            "routing_key": "notifications",
        },
        "holdledger.refunds.process": {
            "queue": "holdledger.refunds",
            "routing_key": "refunds",
        },
    },
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_acks_on_failure_or_timeout=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"confirm_publish": True},
    task_publish_retry=True,
    task_publish_retry_policy={
        "max_retries": 5,
        "interval_start": 0,
        "interval_step": 1,
        "interval_max": 10,
    },
    task_track_started=True,
    timezone="UTC",
    enable_utc=True,
    imports=("holdledger.infrastructure.messaging.tasks",),
    beat_schedule={
        "expire-pending-orders": {
            "task": "holdledger.orders.expire",
            "schedule": 30.0,
        }
    },
)


def _configure_celery_logging(**_kwargs) -> None:
    configure_logging(
        os.getenv("HOLDLEDGER_LOG_LEVEL", "INFO"),
        service="holdledger-celery",
        environment=os.getenv("HOLDLEDGER_ENV"),
    )


after_setup_logger.connect(_configure_celery_logging, weak=False)
after_setup_task_logger.connect(_configure_celery_logging, weak=False)


@celery_app.task(name="holdledger.system.ping")
def ping() -> dict[str, str]:
    """Dependency-free readiness task used to validate the worker bootstrap."""

    return {"status": "pong"}


def declare_broker_topology() -> None:
    with celery_app.connection_for_write() as connection:
        with connection.channel() as channel:
            for queue in task_queues:
                queue.bind(channel).declare()
