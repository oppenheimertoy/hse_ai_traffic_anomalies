import time
import uuid

from aiokafka import ConsumerRecord

from tap.common.kafka import topics
from tap.common.kafka.runner import ConsumerService
from tap.drift_detector.detectors import DriftEvent, FeatureMonitor
from tap.logging import get_logger
from tap.settings import Settings

log = get_logger(__name__)


class DriftDetectorService(ConsumerService):
    group_id = "drift-detector"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.topics = (settings.drift_source_topic,)
        self._monitors: dict[tuple[str, str], FeatureMonitor] = {}
        # (tenant_id, feature, detector) -> monotonic время последнего алерта
        self._last_alert: dict[tuple[str, str, str], float] = {}

    async def handle_batch(self, records: list[ConsumerRecord]) -> None:
        for record in records:
            window = await self.serde.deserialize(record.value)
            if window is None:
                continue
            await self._process_window(window)

    async def _process_window(self, window: dict) -> None:
        tenant_id = window["tenant_id"]
        for feature in self.settings.drift_features:
            value = window.get(feature)
            if value is None:
                continue
            monitor = self._monitors.setdefault(
                (tenant_id, feature),
                FeatureMonitor(),
            )
            for event in monitor.update(float(value)):
                await self._alert(tenant_id, feature, window, event)

    async def _alert(
        self,
        tenant_id: str,
        feature: str,
        window: dict,
        event: DriftEvent,
    ) -> None:
        key = (tenant_id, feature, event.detector)
        now = time.monotonic()
        last = self._last_alert.get(key)
        if last is not None and now - last < self.settings.drift_cooldown_s:
            return
        self._last_alert[key] = now
        alert = {
            "alert_id": str(uuid.uuid4()),
            "tenant_id": tenant_id,
            "source_key": window.get("source_key"),
            "feature_name": feature,
            "detector": event.detector,
            "window_size_s": window.get("window_size_s", 0),
            "detected_at": int(time.time() * 1000),
            "reference_mean": event.reference_mean,
            "current_mean": event.current_mean,
            "n_samples_seen": event.n_samples_seen,
        }
        assert self.producer is not None  # noqa: S101
        await self.producer.send(topics.DRIFT_ALERTS, alert, key=tenant_id)
        log.info(
            "drift_detected",
            tenant_id=tenant_id,
            feature=feature,
            detector=event.detector,
            current_mean=event.current_mean,
            reference_mean=event.reference_mean,
        )
