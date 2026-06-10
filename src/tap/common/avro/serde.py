from pathlib import Path

from schema_registry.client.schema import AvroSchema
from schema_registry.serializers import AsyncAvroMessageSerializer

from tap.common.avro.registry import load_schema, make_registry_client, subject_for


class AvroSerde:
    """Сериализация в Confluent wire format (magic byte + schema id + avro)."""

    def __init__(self, registry_url: str, schemas_dir: Path) -> None:
        self._client = make_registry_client(registry_url)
        self._serializer = AsyncAvroMessageSerializer(self._client)
        self._schemas_dir = schemas_dir
        self._schemas: dict[str, AvroSchema] = {}

    def _schema(self, topic: str) -> AvroSchema:
        if topic not in self._schemas:
            self._schemas[topic] = load_schema(self._schemas_dir, topic)
        return self._schemas[topic]

    async def serialize(self, topic: str, record: dict) -> bytes:
        return await self._serializer.encode_record_with_schema(
            subject_for(topic),
            self._schema(topic),
            record,
        )

    async def deserialize(self, data: bytes) -> dict | None:
        return await self._serializer.decode_message(data)
