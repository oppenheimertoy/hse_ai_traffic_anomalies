"""Регистрация avro-схем в Schema Registry.

Запуск: uv run python docker/init/register_schemas.py [--url http://localhost:8081]
"""

import argparse
import asyncio
import json
from pathlib import Path

from schema_registry.client import AsyncSchemaRegistryClient
from schema_registry.client.schema import AvroSchema

SCHEMAS_DIR = Path(__file__).resolve().parents[2] / "schemas" / "avro"

# одна схема windows.v1 регистрируется под subject каждого windows-топика
SUBJECTS = {
    "uploads.pcap.v1": "uploads.pcap.v1.avsc",
    "flows.raw.v1": "flows.raw.v1.avsc",
    "flows.ocsf.v1": "flows.ocsf.v1.avsc",
    "windows.10s.v1": "windows.v1.avsc",
    "windows.60s.v1": "windows.v1.avsc",
    "windows.1h.v1": "windows.v1.avsc",
    "detections.v1": "detections.v1.avsc",
    "feedback.v1": "feedback.v1.avsc",
    "drift.alerts.v1": "drift.alerts.v1.avsc",
}


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8081")
    args = parser.parse_args()

    client = AsyncSchemaRegistryClient(url=args.url)
    for topic, filename in SUBJECTS.items():
        subject = f"{topic}-value"
        schema = AvroSchema(json.loads((SCHEMAS_DIR / filename).read_text()))
        schema_id = await client.register(subject, schema)
        await client.update_compatibility("BACKWARD", subject)
        print(f"{subject}: id={schema_id}")


if __name__ == "__main__":
    asyncio.run(main())
