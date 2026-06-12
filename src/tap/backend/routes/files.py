import asyncio
import io
import uuid
from datetime import UTC, datetime
from typing import Annotated

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile

from tap.backend.deps import CurrentUser, get_current_user, get_pool
from tap.backend.repo import files as files_repo
from tap.backend.schemas import AnalyzedFileOut, HistoryRequest
from tap.common.kafka import topics
from tap.common.storage.s3 import make_minio_client
from tap.logging import get_logger

log = get_logger(__name__)

router = APIRouter(tags=["files"])


def _file_out(row: asyncpg.Record) -> AnalyzedFileOut:
    return AnalyzedFileOut(
        id=str(row["id"]),
        user_id=str(row["user_id"]),
        file_url=row["file_url"],
        status=row["status"],
        result=files_repo.parse_result(row["result"]),
        error=row["error"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


@router.post("/forward", status_code=201)
async def forward(
    pcap: UploadFile,
    request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    pool: Annotated[asyncpg.Pool, Depends(get_pool)],
) -> AnalyzedFileOut:
    settings = request.app.state.settings
    producer = request.app.state.producer
    filename = pcap.filename or "upload.pcap"
    upload_id = str(uuid.uuid4())
    object_key = f"{user.tenant_id}/{upload_id}/{filename}"

    data = await pcap.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty file")

    client = make_minio_client(settings)
    await asyncio.to_thread(
        client.put_object,
        settings.s3_pcap_bucket,
        object_key,
        io.BytesIO(data),
        len(data),
    )
    await producer.send(
        topics.UPLOADS_PCAP,
        {
            "upload_id": upload_id,
            "tenant_id": user.tenant_id,
            "bucket": settings.s3_pcap_bucket,
            "object_key": object_key,
            "original_filename": filename,
            "size_bytes": len(data),
            "uploaded_at": int(datetime.now(UTC).timestamp() * 1000),
        },
        key=user.tenant_id,
    )
    row = await files_repo.create(
        pool,
        user.user_id,
        f"s3://{settings.s3_pcap_bucket}/{object_key}",
    )
    log.info("pcap_forwarded", upload_id=upload_id, size=len(data))
    return _file_out(row)


@router.post("/history")
async def history(
    body: HistoryRequest,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    pool: Annotated[asyncpg.Pool, Depends(get_pool)],
) -> list[AnalyzedFileOut]:
    ids = [uuid.UUID(i) for i in body.ids] if body.ids else None
    rows = await files_repo.list_for_user(pool, user.user_id, ids)
    return [_file_out(row) for row in rows]
