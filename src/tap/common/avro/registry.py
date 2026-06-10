import json
from pathlib import Path

from schema_registry.client import AsyncSchemaRegistryClient
from schema_registry.client.schema import AvroSchema


def make_registry_client(url: str) -> AsyncSchemaRegistryClient:
    return AsyncSchemaRegistryClient(url=url)


# топики windows.* используют общую схему
_SCHEMA_ALIASES = {
    "windows.10s.v1": "windows.v1",
    "windows.60s.v1": "windows.v1",
    "windows.1h.v1": "windows.v1",
}


def load_schema(schemas_dir: Path, topic: str) -> AvroSchema:
    name = _SCHEMA_ALIASES.get(topic, topic)
    path = schemas_dir / f"{name}.avsc"
    return AvroSchema(json.loads(path.read_text()))


def subject_for(topic: str) -> str:
    return f"{topic}-value"
