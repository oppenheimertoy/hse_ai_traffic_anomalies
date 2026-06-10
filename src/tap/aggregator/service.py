import time
from datetime import UTC, datetime

from aiokafka import ConsumerRecord

from tap.common.kafka import topics
from tap.common.kafka.runner import ConsumerService
from tap.common.models.windows import FEATURE_NAMES, FlowWindow
from tap.common.storage.clickhouse import ClickHouseSink
from tap.aggregator.window_state import WindowStore
from tap.logging import get_logger
from tap.settings import Settings

log = get_logger(__name__)

WINDOW_LABELS = {10: "10s", 60: "60s", 3600: "1h"}

CH_COLUMNS = [
    "tenant_id",
    "source_key",
    "key_type",
    "timestamp",
    "window_end",
    "source_file",
    "n_late_dropped",
    "computed_at",
    *FEATURE_NAMES,
]


def to_millis(value: object) -> int:
    # fastavro декодирует timestamp-millis в datetime
    if isinstance(value, datetime):
        return int(value.timestamp() * 1000)
    return int(value)  # type: ignore[arg-type]


def window_key(event: dict) -> tuple[str, str]:
    """Ключ окна: source_file для pcap, иначе ip локального хоста."""
    source_file = event.get("source_file")
    if source_file:
        return source_file, "FILE"
    src = event.get("src_endpoint") or {}
    dst = event.get("dst_endpoint") or {}
    if src.get("is_local"):
        return src["ip"], "HOST"
    if dst.get("is_local"):
        return dst["ip"], "HOST"
    return src["ip"], "HOST"


class AggregatorService(ConsumerService):
    topics = (topics.FLOWS_OCSF,)
    tick_interval_s = 5.0

    def __init__(self, settings: Settings, window_size_s: int) -> None:
        super().__init__(settings)
        self._size_s = window_size_s
        self._size_ms = window_size_s * 1000
        self._topic = topics.windows_topic(window_size_s)
        self.group_id = f"aggregator-{WINDOW_LABELS[window_size_s]}"
        self._store = WindowStore(
            window_size_s=window_size_s,
            grace_s=settings.window_grace_s,
            idle_flush_s=settings.window_idle_flush_s,
            max_open=settings.window_max_open,
        )
        self._sink = ClickHouseSink(
            settings,
            f"windows_{WINDOW_LABELS[window_size_s]}",
            CH_COLUMNS,
        )

    async def on_start(self) -> None:
        await self._sink.start()

    async def on_stop(self) -> None:
        await self._flush(self._store.pop_idle())
        await self._sink.close()

    async def handle_batch(self, records: list[ConsumerRecord]) -> None:
        for record in records:
            event = await self.serde.deserialize(record.value)
            if event is None:
                continue
            source_key, key_type = window_key(event)
            self._store.add(
                event["tenant_id"],
                source_key,
                key_type,
                to_millis(event["time"]),
                event,
            )
        await self._flush(self._store.pop_ready())

    async def on_tick(self) -> None:
        await self._flush(self._store.pop_idle())
        await self._sink.maybe_flush()

    async def _flush(self, ready: list) -> None:
        assert self.producer is not None  # noqa: S101
        if not ready:
            return
        computed_at = int(time.time() * 1000)
        for win, n_late in ready:
            window = FlowWindow(
                tenant_id=win.tenant_id,
                source_key=win.source_key,
                key_type=win.key_type,
                window_size_s=self._size_s,
                window_start=win.window_start,
                window_end=win.window_start + self._size_ms,
                n_late_dropped=n_late,
                computed_at=computed_at,
                **win.acc.features(),
            )
            await self.producer.send(
                self._topic,
                window.model_dump(),
                key=window.tenant_id,
            )
            self._sink.add(self._ch_row(window))
        await self._sink.maybe_flush()
        log.info("windows_flushed", n=len(ready), open=self._store.n_open)

    def _ch_row(self, w: FlowWindow) -> list:
        def dt(ms: int) -> datetime:
            return datetime.fromtimestamp(ms / 1000, tz=UTC)

        return [
            w.tenant_id,
            w.source_key,
            w.key_type,
            dt(w.window_start),
            dt(w.window_end),
            w.source_key if w.key_type == "FILE" else None,
            w.n_late_dropped,
            dt(w.computed_at),
            *(getattr(w, name) for name in FEATURE_NAMES),
        ]
