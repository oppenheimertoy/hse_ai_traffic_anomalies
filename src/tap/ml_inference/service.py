import asyncio
import json
import time
import uuid
from datetime import UTC, datetime

from aiokafka import ConsumerRecord

from tap.common.kafka import topics
from tap.common.kafka.runner import ConsumerService
from tap.common.storage.clickhouse import ClickHouseSink
from tap.logging import get_logger
from tap.ml.ensemble import ScoredWindow
from tap.ml_inference.runtime import EnsembleRuntime
from tap.settings import Settings

log = get_logger(__name__)

CH_COLUMNS = [
    "tenant_id",
    "detection_id",
    "source_key",
    "key_type",
    "timestamp",
    "window_end",
    "window_size_s",
    "final_score",
    "threshold",
    "is_anomaly",
    "tier_scores",
    "model_version",
    "computed_at",
]


def to_millis(value: object) -> int:
    # fastavro декодирует timestamp-millis в datetime
    if isinstance(value, datetime):
        return int(value.timestamp() * 1000)
    return int(value)  # type: ignore[arg-type]


def build_detection(
    window: dict,
    scored: ScoredWindow,
    model_version: str,
    computed_at: int,
) -> dict:
    return {
        "detection_id": str(uuid.uuid4()),
        "tenant_id": window["tenant_id"],
        "source_key": window["source_key"],
        "key_type": window["key_type"],
        "window_size_s": window["window_size_s"],
        "window_start": to_millis(window["window_start"]),
        "window_end": to_millis(window["window_end"]),
        "final_score": scored.final_score,
        "threshold": scored.threshold,
        "is_anomaly": scored.is_anomaly,
        "tier_scores": scored.tier_scores,
        "model_version": model_version,
        "computed_at": computed_at,
    }


class MLInferenceService(ConsumerService):
    topics = (topics.WINDOWS_10S, topics.WINDOWS_60S, topics.WINDOWS_1H)
    group_id = "ml-inference"
    tick_interval_s = 10.0

    def __init__(
        self,
        settings: Settings,
        runtime: EnsembleRuntime | None = None,
    ) -> None:
        super().__init__(settings)
        self.runtime = runtime or EnsembleRuntime(settings)
        self._sink = ClickHouseSink(settings, "detections", CH_COLUMNS)

    async def on_start(self) -> None:
        await self._sink.start()
        await asyncio.to_thread(self.runtime.load_initial)

    async def on_stop(self) -> None:
        await self._sink.close()

    async def handle_batch(self, records: list[ConsumerRecord]) -> None:
        assert self.producer is not None  # noqa: S101
        windows = []
        for record in records:
            event = await self.serde.deserialize(record.value)
            if event is not None:
                windows.append(event)
        if not windows:
            return
        results = await asyncio.to_thread(self.runtime.score_batch, windows)
        computed_at = int(time.time() * 1000)
        n_anomalies = 0
        for window, (scored, model_version) in zip(windows, results, strict=True):
            detection = build_detection(window, scored, model_version, computed_at)
            n_anomalies += int(scored.is_anomaly)
            await self.producer.send(
                topics.DETECTIONS,
                detection,
                key=detection["tenant_id"],
            )
            self._sink.add(self._ch_row(detection))
        await self._sink.maybe_flush()
        log.info("windows_scored", n=len(windows), anomalies=n_anomalies)

    async def on_tick(self) -> None:
        await asyncio.to_thread(self.runtime.refresh)
        await self._sink.maybe_flush()

    def _ch_row(self, d: dict) -> list:
        def dt(ms: int) -> datetime:
            return datetime.fromtimestamp(ms / 1000, tz=UTC)

        return [
            d["tenant_id"],
            d["detection_id"],
            d["source_key"],
            d["key_type"],
            dt(d["window_start"]),
            dt(d["window_end"]),
            d["window_size_s"],
            d["final_score"],
            d["threshold"],
            int(d["is_anomaly"]),
            json.dumps(d["tier_scores"]),
            d["model_version"],
            dt(d["computed_at"]),
        ]
