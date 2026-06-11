import asyncio
import contextlib
import time
from datetime import UTC, date, datetime

import asyncpg
from aiokafka import ConsumerRecord

from tap.common.kafka import topics
from tap.common.kafka.runner import ConsumerService
from tap.common.models.windows import WINDOW_LABELS
from tap.common.storage.pg import create_pool
from tap.logging import get_logger
from tap.retrain import jobs
from tap.retrain.dataset import list_tenants_sync
from tap.retrain.train_tenant import retrain_tenant_sync
from tap.settings import Settings

log = get_logger(__name__)


class RetrainOrchestrator(ConsumerService):
    """Очередь retrain-заявок: drift-алерты + ежедневный cron.

    Однопоточный воркер: ретрены тяжёлые, на CPU их не параллелим.
    """

    topics = (topics.DRIFT_ALERTS,)
    group_id = "retrain-orchestrator"
    use_producer = False
    tick_interval_s = 30.0

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self._queue: asyncio.Queue[tuple[str, str, str]] = asyncio.Queue()
        self._queued: set[tuple[str, str]] = set()
        self._last_run: dict[tuple[str, str], float] = {}
        self._pool: asyncpg.Pool | None = None
        self._worker_task: asyncio.Task | None = None
        self._last_cron_date: date | None = None

    async def on_start(self) -> None:
        self._pool = await create_pool(self.settings)
        self._worker_task = asyncio.create_task(self._worker())

    async def on_stop(self) -> None:
        if self._worker_task is not None:
            self._worker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._worker_task
        if self._pool is not None:
            await self._pool.close()

    async def handle_batch(self, records: list[ConsumerRecord]) -> None:
        for record in records:
            alert = await self.serde.deserialize(record.value)
            if alert is None:
                continue
            label = WINDOW_LABELS.get(alert.get("window_size_s"))
            if label is None:
                continue
            self.enqueue(alert["tenant_id"], label, "drift")

    async def on_tick(self) -> None:
        await self._maybe_cron()

    def enqueue(self, tenant_id: str, label: str, trigger: str) -> bool:
        key = (tenant_id, label)
        if key in self._queued:
            return False
        last = self._last_run.get(key)
        if (
            last is not None
            and time.monotonic() - last < self.settings.retrain_min_interval_s
        ):
            log.info("retrain_cooldown", tenant=tenant_id, label=label)
            return False
        self._queued.add(key)
        self._queue.put_nowait((tenant_id, label, trigger))
        log.info("retrain_enqueued", tenant=tenant_id, label=label, trigger=trigger)
        return True

    async def _maybe_cron(self) -> None:
        now = datetime.now(UTC)
        if now.hour != self.settings.retrain_cron_hour:
            return
        if self._last_cron_date == now.date():
            return
        self._last_cron_date = now.date()
        for label in WINDOW_LABELS.values():
            tenants = await asyncio.to_thread(
                list_tenants_sync,
                self.settings,
                label,
                self.settings.retrain_lookback_days,
            )
            for tenant_id in tenants:
                self.enqueue(tenant_id, label, "cron")

    async def _worker(self) -> None:
        assert self._pool is not None  # noqa: S101
        while True:
            tenant_id, label, trigger = await self._queue.get()
            self._queued.discard((tenant_id, label))
            self._last_run[(tenant_id, label)] = time.monotonic()
            job_id = await jobs.create_job(self._pool, tenant_id, label, trigger)
            try:
                summary = await asyncio.to_thread(
                    retrain_tenant_sync,
                    self.settings,
                    tenant_id,
                    label,
                    trigger,
                )
            except Exception as exc:
                log.exception("retrain_failed", tenant=tenant_id, label=label)
                await jobs.finish_job(
                    self._pool,
                    job_id,
                    "failed",
                    {"error": str(exc)},
                )
                continue
            await jobs.finish_job(self._pool, job_id, summary["status"], summary)
            log.info(
                "retrain_finished",
                tenant=tenant_id,
                label=label,
                status=summary["status"],
            )
