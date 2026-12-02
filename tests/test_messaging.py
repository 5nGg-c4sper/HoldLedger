from types import SimpleNamespace
from uuid import uuid4

import pytest
from celery.exceptions import Reject

from holdledger.application.reliability import OutboxMessage
from holdledger.infrastructure.messaging import tasks


def test_exhausted_consumer_rejects_message_without_requeue(monkeypatch) -> None:
    async def always_fails(message: OutboxMessage, consumer: str) -> None:
        raise RuntimeError("consumer failed")

    monkeypatch.setattr(tasks, "_consume", always_fails)
    task = SimpleNamespace(
        request=SimpleNamespace(retries=3),
        max_retries=3,
    )
    message = OutboxMessage(
        id=uuid4(),
        tenant_id=uuid4(),
        event_type="TEST_ALWAYS_FAIL",
        payload={},
        trace_id=None,
        request_id=None,
        attempts=3,
    )

    with pytest.raises(Reject) as rejected:
        tasks._run_consumer(task, message, "notification")

    assert rejected.value.requeue is False
