from aiokafka import AIOKafkaProducer

from tap.common.avro.serde import AvroSerde
from tap.settings import Settings


class AvroProducer:
    def __init__(self, settings: Settings, serde: AvroSerde) -> None:
        self._serde = serde
        self._producer = AIOKafkaProducer(
            bootstrap_servers=settings.kafka_bootstrap_servers,
            acks="all",
            enable_idempotence=True,
            compression_type="zstd",
            linger_ms=50,
        )

    async def start(self) -> None:
        await self._producer.start()

    async def stop(self) -> None:
        await self._producer.stop()

    async def send(self, topic: str, record: dict, key: str | None = None) -> None:
        value = await self._serde.serialize(topic, record)
        await self._producer.send(topic, value=value, key=key.encode() if key else None)

    async def send_raw(
        self,
        topic: str,
        value: bytes,
        key: str | None = None,
    ) -> None:
        await self._producer.send(topic, value=value, key=key.encode() if key else None)

    async def flush(self) -> None:
        await self._producer.flush()
