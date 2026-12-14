import json
from collections.abc import Awaitable, Callable

import aio_pika
from aio_pika.abc import AbstractIncomingMessage

from . import topology


class Mq:
    def __init__(self, connection, channel, exchange):
        self.connection = connection
        self.channel = channel
        self.exchange = exchange

    @classmethod
    async def connect(cls, url: str) -> "Mq":
        connection = await aio_pika.connect_robust(url, client_properties={"connection_name": "bot"})
        channel = await connection.channel()
        await channel.set_qos(prefetch_count=10)
        exchange = await topology.declare(channel)
        return cls(connection, channel, exchange)

    async def publish_task(self, payload: dict) -> None:
        await self.exchange.publish(
            aio_pika.Message(
                body=json.dumps(payload, ensure_ascii=False).encode(),
                content_type="application/json",
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                message_id=payload["task_id"],
            ),
            routing_key=topology.RK_TASK,
        )

    async def consume(
        self, queue_name: str, handler: Callable[[AbstractIncomingMessage], Awaitable[None]]
    ) -> None:
        queue = await self.channel.get_queue(queue_name)
        await queue.consume(handler)

    async def close(self) -> None:
        await self.connection.close()
