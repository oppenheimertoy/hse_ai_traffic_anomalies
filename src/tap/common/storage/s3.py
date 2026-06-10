import asyncio
from pathlib import Path

from minio import Minio

from tap.settings import Settings


def make_minio_client(settings: Settings) -> Minio:
    return Minio(
        settings.s3_endpoint,
        access_key=settings.s3_access_key,
        secret_key=settings.s3_secret_key,
        secure=settings.s3_secure,
    )


async def download_file(
    client: Minio,
    bucket: str,
    object_key: str,
    dest: Path,
) -> None:
    await asyncio.to_thread(client.fget_object, bucket, object_key, str(dest))
