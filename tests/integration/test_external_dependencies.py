import json
import os
from uuid import uuid4

import aio_pika
import pytest
from redis.asyncio import Redis

TEST_REDIS_URL = os.getenv("HOLDLEDGER_TEST_REDIS_URL")
TEST_RABBITMQ_URL = os.getenv("HOLDLEDGER_TEST_RABBITMQ_URL")


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.skipif(not TEST_REDIS_URL, reason="HOLDLEDGER_TEST_REDIS_URL is not set")
async def test_redis_set_get_ttl_and_delete() -> None:
    client = Redis.from_url(str(TEST_REDIS_URL), decode_responses=True)
    key = f"holdledger:test:{uuid4()}"
    try:
        assert await client.set(key, "ready", ex=30, nx=True)
        assert await client.get(key) == "ready"
        assert 0 < await client.ttl(key) <= 30
        assert await client.delete(key) == 1
        assert await client.get(key) is None
    finally:
        await client.delete(key)
        await client.aclose()


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.skipif(not TEST_RABBITMQ_URL, reason="HOLDLEDGER_TEST_RABBITMQ_URL is not set")
async def test_rabbitmq_publish_consume_and_ack() -> None:
    connection = await aio_pika.connect_robust(str(TEST_RABBITMQ_URL))
    body = json.dumps({"probe": str(uuid4()), "status": "ready"}).encode()
    try:
        channel = await connection.channel(publisher_confirms=True)
        exchange = await channel.declare_exchange(
            "holdledger.events",
            aio_pika.ExchangeType.DIRECT,
            durable=True,
        )
        queue = await channel.declare_queue("", exclusive=True, auto_delete=True)
        await queue.bind(exchange, routing_key="default")
        await exchange.publish(
            aio_pika.Message(
                body=body,
                content_type="application/json",
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            ),
            routing_key="default",
        )

        incoming = await queue.get(timeout=5, fail=False)
        assert incoming is not None
        assert json.loads(incoming.body) == json.loads(body)
        await incoming.ack()
    finally:
        await connection.close()
