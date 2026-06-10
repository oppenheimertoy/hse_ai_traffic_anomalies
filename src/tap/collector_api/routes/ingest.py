import asyncio
import time
import uuid
from typing import Annotated

import orjson
from aiokafka.errors import KafkaError
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError

from tap.collector_api.auth import authenticate
from tap.common.kafka import topics
from tap.common.models.zeek import ZeekConn
from tap.logging import get_logger

log = get_logger(__name__)

router = APIRouter(prefix="/v1/ingest")


def parse_records(body: bytes) -> list[dict]:
    """Принимаем и JSON-массив, и NDJSON."""
    stripped = body.strip()
    if not stripped:
        return []
    if stripped.startswith(b"["):
        return orjson.loads(stripped)
    return [orjson.loads(line) for line in stripped.splitlines() if line.strip()]


@router.post("/zeek_conn", status_code=202)
async def ingest_zeek_conn(
    request: Request,
    auth: Annotated[tuple[str, str], Depends(authenticate)],
) -> dict:
    tenant_id, sensor_cn = auth
    settings = request.app.state.settings

    body = await request.body()
    if len(body) > settings.collector_max_body_bytes:
        raise HTTPException(status_code=413, detail="body too large")

    try:
        records = parse_records(body)
        conns = [ZeekConn.model_validate(r) for r in records]
    except (orjson.JSONDecodeError, ValueError, ValidationError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    producer = request.app.state.producer
    ingested_at = int(time.time() * 1000)
    try:
        async with asyncio.timeout(settings.collector_send_timeout_s):
            for conn in conns:
                envelope = {
                    "event_id": str(uuid.uuid4()),
                    "tenant_id": tenant_id,
                    "source_type": "ZEEK_CONN",
                    "source_id": sensor_cn,
                    "source_file": None,
                    "ingested_at": ingested_at,
                    "payload": ("tap.v1.ZeekConn", conn.model_dump()),
                }
                await producer.send(topics.FLOWS_RAW, envelope, key=tenant_id)
    except (TimeoutError, KafkaError) as exc:
        # backpressure: брокер не успевает — пусть сенсор ретраит
        log.warning("ingest_backpressure", sensor_cn=sensor_cn, error=str(exc))
        raise HTTPException(
            status_code=503,
            detail="kafka unavailable",
            headers={"Retry-After": "5"},
        ) from exc

    return {"accepted": len(conns)}
