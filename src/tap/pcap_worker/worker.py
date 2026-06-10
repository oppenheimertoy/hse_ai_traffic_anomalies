import tempfile
import time
import uuid
from pathlib import Path

import orjson
from aiokafka import ConsumerRecord
from pydantic import BaseModel

from tap.common.kafka import topics
from tap.common.kafka.runner import ConsumerService
from tap.common.models.zeek import ZeekConn, ZeekDns, ZeekSsl
from tap.common.storage.s3 import download_file, make_minio_client
from tap.logging import get_logger
from tap.pcap_worker.zeek_runner import run_zeek
from tap.settings import Settings

log = get_logger(__name__)

# лог zeek -> (source_type в envelope, модель, ветка union в flows.raw.v1)
LOG_KINDS: dict[str, tuple[str, type[BaseModel], str]] = {
    "conn.log": ("ZEEK_CONN", ZeekConn, "tap.v1.ZeekConn"),
    "dns.log": ("ZEEK_DNS", ZeekDns, "tap.v1.ZeekDns"),
    "ssl.log": ("ZEEK_SSL", ZeekSsl, "tap.v1.ZeekSsl"),
}


class PcapWorkerService(ConsumerService):
    topics = (topics.UPLOADS_PCAP,)
    group_id = "pcap-worker"
    max_records = 1
    # zeek на большом pcap может работать десятки минут
    max_poll_interval_ms = 1_800_000

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self._minio = make_minio_client(settings)

    async def handle_batch(self, records: list[ConsumerRecord]) -> None:
        for record in records:
            upload = await self.serde.deserialize(record.value)
            if upload is None:
                continue
            try:
                n_events = await self._process(upload)
            except Exception as exc:  # noqa: BLE001 — битый pcap не должен валить воркер
                await self._to_dlq(upload, exc)
                continue
            log.info(
                "pcap_processed",
                upload_id=upload["upload_id"],
                tenant_id=upload["tenant_id"],
                events=n_events,
            )

    async def _process(self, upload: dict) -> int:
        with tempfile.TemporaryDirectory(prefix="tap-pcap-") as tmp:
            workdir = Path(tmp)
            pcap_path = workdir / "input.pcap"
            await download_file(
                self._minio,
                upload["bucket"],
                upload["object_key"],
                pcap_path,
            )
            await run_zeek(self.settings.zeek_binary, pcap_path, workdir)

            sent = 0
            for log_name, (source_type, model, branch) in LOG_KINDS.items():
                if source_type == "ZEEK_DNS" and not self.settings.pcap_parse_dns:
                    continue
                if source_type == "ZEEK_SSL" and not self.settings.pcap_parse_ssl:
                    continue
                path = workdir / log_name
                if not path.exists():
                    continue
                sent += await self._publish_log(
                    path,
                    upload,
                    source_type,
                    model,
                    branch,
                )
            return sent

    async def _publish_log(
        self,
        path: Path,
        upload: dict,
        source_type: str,
        model: type[BaseModel],
        branch: str,
    ) -> int:
        assert self.producer is not None  # noqa: S101
        tenant_id = upload["tenant_id"]
        source_file = upload["original_filename"] or upload["object_key"]
        sent = 0
        with path.open("rb") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line:
                    continue
                payload = model.model_validate(orjson.loads(line))
                envelope = {
                    "event_id": str(uuid.uuid4()),
                    "tenant_id": tenant_id,
                    "source_type": source_type,
                    "source_id": f"pcap:{upload['upload_id']}",
                    "source_file": source_file,
                    "ingested_at": int(time.time() * 1000),
                    # ветка union указывается явно: схемы Zeek-логов
                    # перекрываются по обязательным полям
                    "payload": (branch, payload.model_dump()),
                }
                await self.producer.send(topics.FLOWS_RAW, envelope, key=tenant_id)
                sent += 1
        return sent

    async def _to_dlq(self, upload: dict, exc: Exception) -> None:
        assert self.producer is not None  # noqa: S101
        log.warning(
            "pcap_failed",
            upload_id=upload.get("upload_id"),
            error=str(exc),
        )
        message = orjson.dumps({"error": str(exc), "upload": upload})
        await self.producer.send_raw(topics.UPLOADS_PCAP_DLQ, message)
