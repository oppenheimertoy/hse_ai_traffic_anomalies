import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime

import asyncpg
from aiokafka import ConsumerRecord

from tap.asset_inventory.roles import infer_role
from tap.common.kafka import topics
from tap.common.kafka.runner import ConsumerService
from tap.common.storage.pg import create_pool
from tap.logging import get_logger
from tap.settings import Settings

log = get_logger(__name__)

OCSF_STATUS_SUCCESS = 1

UPSERT_SQL = """
INSERT INTO assets (tenant_id, host_ip, mac, role, first_seen, last_seen)
VALUES ($1, $2, $3, $4, $5, $6)
ON CONFLICT (tenant_id, host_ip) DO UPDATE SET
    mac = COALESCE(EXCLUDED.mac, assets.mac),
    role = COALESCE(EXCLUDED.role, assets.role),
    last_seen = GREATEST(assets.last_seen, EXCLUDED.last_seen)
"""


@dataclass
class HostState:
    mac: str | None = None
    first_seen_ms: int = 0
    last_seen_ms: int = 0
    responder_ports: Counter = field(default_factory=Counter)
    dirty: bool = False
    last_flush: float = 0.0  # monotonic; 0 — ещё не сбрасывался


def to_millis(value: object) -> int:
    if isinstance(value, datetime):
        return int(value.timestamp() * 1000)
    return int(value)  # type: ignore[arg-type]


class AssetInventoryService(ConsumerService):
    topics = (topics.FLOWS_OCSF,)
    group_id = "asset-inventory"
    use_producer = False

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.tick_interval_s = float(settings.inventory_flush_interval_s)
        self._pool: asyncpg.Pool | None = None
        self._hosts: dict[tuple[str, str], HostState] = {}

    async def on_start(self) -> None:
        self._pool = await create_pool(self.settings)

    async def on_stop(self) -> None:
        await self._flush(force=True)
        if self._pool is not None:
            await self._pool.close()

    async def handle_batch(self, records: list[ConsumerRecord]) -> None:
        for record in records:
            event = await self.serde.deserialize(record.value)
            if event is None:
                continue
            self._observe(event)

    async def on_tick(self) -> None:
        await self._flush()

    def _observe(self, event: dict) -> None:
        tenant_id = event["tenant_id"]
        time_ms = to_millis(event["time"])
        src = event.get("src_endpoint") or {}
        dst = event.get("dst_endpoint") or {}
        for endpoint, is_responder in ((src, False), (dst, True)):
            if not endpoint.get("is_local") or not endpoint.get("ip"):
                continue
            state = self._hosts.setdefault((tenant_id, endpoint["ip"]), HostState())
            if state.first_seen_ms == 0 or time_ms < state.first_seen_ms:
                state.first_seen_ms = time_ms
            state.last_seen_ms = max(state.last_seen_ms, time_ms)
            if endpoint.get("mac"):
                state.mac = endpoint["mac"]
            if (
                is_responder
                and endpoint.get("port") is not None
                and event.get("status_id") == OCSF_STATUS_SUCCESS
            ):
                state.responder_ports[endpoint["port"]] += 1
            state.dirty = True

    async def _flush(self, force: bool = False) -> None:
        assert self._pool is not None  # noqa: S101
        now = time.monotonic()
        rows = []
        flushed = []
        for (tenant_id, ip), state in self._hosts.items():
            if not state.dirty:
                continue
            debounced = now - state.last_flush < self.settings.inventory_debounce_s
            if debounced and state.last_flush > 0 and not force:
                continue
            rows.append(
                (
                    tenant_id,
                    ip,
                    state.mac,
                    infer_role(state.responder_ports),
                    datetime.fromtimestamp(state.first_seen_ms / 1000, tz=UTC),
                    datetime.fromtimestamp(state.last_seen_ms / 1000, tz=UTC),
                ),
            )
            flushed.append(state)
        if not rows:
            return
        await self._pool.executemany(UPSERT_SQL, rows)
        for state in flushed:
            state.dirty = False
            state.last_flush = now
        log.info("assets_upserted", n=len(rows), tracked=len(self._hosts))
