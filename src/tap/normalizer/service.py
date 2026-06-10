import base64

import asyncpg
import orjson
from aiokafka import ConsumerRecord
from cachetools import TTLCache

from tap.common.kafka import topics
from tap.common.kafka.runner import ConsumerService
from tap.common.models.netflow import GoflowRecord
from tap.common.models.ocsf import NetworkActivity
from tap.common.models.zeek import ZeekConn
from tap.common.storage.pg import create_pool
from tap.logging import get_logger
from tap.normalizer.enrich import AssetEnricher
from tap.normalizer.mappers.netflow import map_goflow
from tap.normalizer.mappers.zeek_conn import map_zeek_conn
from tap.settings import Settings

log = get_logger(__name__)


class UnknownSamplerError(Exception):
    pass


class NormalizerService(ConsumerService):
    topics = (topics.FLOWS_RAW, topics.FLOWS_NETFLOW_RAW)
    group_id = "ocsf-normalizer"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self._pool: asyncpg.Pool | None = None
        self._enricher: AssetEnricher | None = None
        self._sampler_cache: TTLCache = TTLCache(
            maxsize=10_000,
            ttl=settings.sensor_cache_ttl_s,
        )

    async def on_start(self) -> None:
        self._pool = await create_pool(self.settings)
        self._enricher = AssetEnricher(self._pool, self.settings)

    async def on_stop(self) -> None:
        if self._enricher is not None:
            await self._enricher.close()
        if self._pool is not None:
            await self._pool.close()

    async def handle_batch(self, records: list[ConsumerRecord]) -> None:
        assert self.producer is not None  # noqa: S101
        assert self._enricher is not None  # noqa: S101
        for record in records:
            try:
                event = await self._map_record(record)
            except Exception as exc:  # noqa: BLE001 — битая запись не должна валить пайплайн
                await self._to_dlq(record, exc)
                continue
            if event is None:
                continue
            await self._enricher.enrich(event)
            await self.producer.send(
                topics.FLOWS_OCSF,
                event.model_dump(),
                key=event.tenant_id,
            )

    async def _map_record(self, record: ConsumerRecord) -> NetworkActivity | None:
        if record.topic == topics.FLOWS_NETFLOW_RAW:
            rec = GoflowRecord.model_validate(orjson.loads(record.value))
            tenant_id = await self._tenant_for_sampler(rec.sampler_address)
            if tenant_id is None:
                raise UnknownSamplerError(rec.sampler_address)
            return map_goflow(rec, tenant_id=tenant_id)

        envelope = await self.serde.deserialize(record.value)
        if envelope is None:
            return None
        if envelope["source_type"] == "ZEEK_CONN":
            conn = ZeekConn.model_validate(envelope["payload"])
            return map_zeek_conn(
                conn,
                tenant_id=envelope["tenant_id"],
                source_file=envelope.get("source_file"),
                original_event_uid=envelope.get("event_id"),
            )
        # DNS/SSL (L7-метаданные) пока не нормализуем — задел на OCSF 4003/4005
        return None

    async def _tenant_for_sampler(self, sampler_address: str) -> str | None:
        if sampler_address in self._sampler_cache:
            return self._sampler_cache[sampler_address]
        assert self._pool is not None  # noqa: S101
        tenant_id = await self._pool.fetchval(
            "SELECT tenant_id FROM sensors"
            " WHERE kind = 'netflow' AND source_addr = $1 AND enabled",
            sampler_address,
        )
        self._sampler_cache[sampler_address] = tenant_id
        return tenant_id

    async def _to_dlq(self, record: ConsumerRecord, exc: Exception) -> None:
        assert self.producer is not None  # noqa: S101
        log.warning(
            "normalize_failed",
            topic=record.topic,
            offset=record.offset,
            error=str(exc),
        )
        message = orjson.dumps(
            {
                "error": str(exc),
                "topic": record.topic,
                "partition": record.partition,
                "offset": record.offset,
                "value_b64": base64.b64encode(record.value).decode(),
            },
        )
        await self.producer.send_raw(topics.FLOWS_RAW_DLQ, message)
