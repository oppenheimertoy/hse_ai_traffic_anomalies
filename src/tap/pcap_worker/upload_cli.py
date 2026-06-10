import argparse
import asyncio
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

from tap.common.avro.serde import AvroSerde
from tap.common.kafka import topics
from tap.common.kafka.producer import AvroProducer
from tap.common.storage.s3 import make_minio_client
from tap.settings import Settings


async def upload_pcap(settings: Settings, pcap: Path, tenant_id: str) -> str:
    upload_id = str(uuid.uuid4())
    object_key = f"{tenant_id}/{upload_id}/{pcap.name}"

    client = make_minio_client(settings)
    await asyncio.to_thread(
        client.fput_object,
        settings.s3_pcap_bucket,
        object_key,
        str(pcap),
    )

    serde = AvroSerde(settings.schema_registry_url, settings.schemas_dir)
    producer = AvroProducer(settings, serde)
    await producer.start()
    try:
        await producer.send(
            topics.UPLOADS_PCAP,
            {
                "upload_id": upload_id,
                "tenant_id": tenant_id,
                "bucket": settings.s3_pcap_bucket,
                "object_key": object_key,
                "original_filename": pcap.name,
                "size_bytes": pcap.stat().st_size,
                "uploaded_at": int(datetime.now(UTC).timestamp() * 1000),
            },
            key=tenant_id,
        )
        await producer.flush()
    finally:
        await producer.stop()
    return upload_id


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Загрузка pcap в MinIO и публикация события в uploads.pcap.v1",
    )
    parser.add_argument("pcap", type=Path)
    parser.add_argument("--tenant", default="default")
    args = parser.parse_args()
    if not args.pcap.is_file():
        sys.exit(f"file not found: {args.pcap}")
    settings = Settings()
    upload_id = asyncio.run(upload_pcap(settings, args.pcap, args.tenant))
    print(upload_id)  # noqa: T201


if __name__ == "__main__":
    main()
