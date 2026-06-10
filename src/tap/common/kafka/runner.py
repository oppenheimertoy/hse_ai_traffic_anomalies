import asyncio
import time
from collections.abc import Sequence

from aiokafka import AIOKafkaConsumer, ConsumerRecord

from tap.common.avro.serde import AvroSerde
from tap.common.kafka.producer import AvroProducer
from tap.common.shutdown import install_shutdown_event
from tap.logging import get_logger
from tap.settings import Settings

log = get_logger(__name__)


class ConsumerService:
    """Базовый async-раннер kafka-консьюмера.

    Семантика at-least-once: offset коммитится после обработки батча
    и flush'а продюсера, дедупликация — на стороне приёмников
    (ReplacingMergeTree в ClickHouse, upsert в Postgres).
    """

    topics: Sequence[str] = ()
    group_id: str = ""
    use_producer: bool = True
    max_records: int = 500
    max_poll_interval_ms: int = 300_000
    tick_interval_s: float | None = None

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.serde = AvroSerde(settings.schema_registry_url, settings.schemas_dir)
        self.producer: AvroProducer | None = None
        self.consumer: AIOKafkaConsumer | None = None

    async def handle_batch(self, records: list[ConsumerRecord]) -> None:
        raise NotImplementedError

    async def on_start(self) -> None:
        pass

    async def on_stop(self) -> None:
        pass

    async def on_tick(self) -> None:
        pass

    async def run(self) -> None:
        stop = install_shutdown_event()
        self.consumer = AIOKafkaConsumer(
            *self.topics,
            bootstrap_servers=self.settings.kafka_bootstrap_servers,
            group_id=self.group_id,
            enable_auto_commit=False,
            auto_offset_reset="earliest",
            max_poll_interval_ms=self.max_poll_interval_ms,
        )
        if self.use_producer:
            self.producer = AvroProducer(self.settings, self.serde)
            await self.producer.start()
        await self.consumer.start()
        await self.on_start()
        log.info("consumer_started", group_id=self.group_id, topics=list(self.topics))

        last_tick = time.monotonic()
        try:
            while not stop.is_set():
                batches = await self.consumer.getmany(
                    timeout_ms=500,
                    max_records=self.max_records,
                )
                records = [r for batch in batches.values() for r in batch]
                if records:
                    await self.handle_batch(records)
                    if self.producer:
                        await self.producer.flush()
                    await self.consumer.commit()
                now = time.monotonic()
                if (
                    self.tick_interval_s is not None
                    and now - last_tick >= self.tick_interval_s
                ):
                    last_tick = now
                    await self.on_tick()
                    if self.producer:
                        await self.producer.flush()
        finally:
            log.info("consumer_stopping", group_id=self.group_id)
            await self.on_stop()
            if self.producer:
                await self.producer.flush()
                await self.producer.stop()
            await self.consumer.stop()


def run_service(service: ConsumerService) -> None:
    asyncio.run(service.run())
