import asyncio
from io import BytesIO
from pathlib import Path
from typing import Tuple

from minio import Minio


class MinioStorage:
    def __init__(
        self,
        endpoint: str,
        access_key: str,
        secret_key: str,
        secure: bool = False,
    ) -> None:
        self._client = Minio(
            endpoint=endpoint,
            access_key=access_key,
            secret_key=secret_key,
            secure=secure,
        )

    def _ensure_bucket(self, bucket: str) -> None:
        if not self._client.bucket_exists(bucket):
            self._client.make_bucket(bucket)

    async def upload_bytes(
        self,
        object_name: str,
        content: bytes,
        bucket: str,
        content_type: str = "file/pcap",
    ) -> str:
        def _upload() -> str:
            self._ensure_bucket(bucket)
            self._client.put_object(
                bucket_name=bucket,
                object_name=object_name,
                data=BytesIO(content),
                length=len(content),
                content_type=content_type,
            )
            return f"{bucket}/{object_name}"

        return await asyncio.to_thread(_upload)

    async def download_bytes(
        self,
        object_name: str,
        bucket: str = "pcap",
    ) -> Tuple[bytes, str]:
        def _download() -> Tuple[bytes, str]:
            response = self._client.get_object(bucket, object_name)
            try:
                data = response.read()
                content_type = response.headers.get("Content-Type", "file/pcap")
            finally:
                response.close()
                response.release_conn()
            return data, content_type

        return await asyncio.to_thread(_download)

    async def upload_file(self, local_path: str, minio_path: str) -> str:
        """Upload file from local filesystem to minio"""
        def _upload() -> str:
            # Extract bucket from path (first part before /)
            parts = minio_path.split("/", 1)
            if len(parts) == 2:
                bucket, object_name = parts
            else:
                bucket = "pcap"
                object_name = minio_path
            
            self._ensure_bucket(bucket)
            self._client.fput_object(
                bucket_name=bucket,
                object_name=object_name,
                file_path=local_path,
            )
            return f"{bucket}/{object_name}"

        return await asyncio.to_thread(_upload)

    async def download_file(self, minio_path: str, local_path: str) -> None:
        """Download file from minio to local filesystem"""
        def _download() -> None:
            # Extract bucket and object name
            parts = minio_path.split("/", 1)
            if len(parts) == 2:
                bucket, object_name = parts
            else:
                bucket = "pcap"
                object_name = minio_path
            
            # Ensure local directory exists
            Path(local_path).parent.mkdir(parents=True, exist_ok=True)
            
            self._client.fget_object(
                bucket_name=bucket,
                object_name=object_name,
                file_path=local_path,
            )

        await asyncio.to_thread(_download)

    async def list_files(self, prefix: str) -> list[str]:
        """List files with given prefix"""
        def _list() -> list[str]:
            parts = prefix.split("/", 1)
            if len(parts) == 2:
                bucket, object_prefix = parts
            else:
                bucket = "pcap"
                object_prefix = prefix
            
            objects = self._client.list_objects(bucket, prefix=object_prefix, recursive=True)
            return [f"{bucket}/{obj.object_name}" for obj in objects]

        return await asyncio.to_thread(_list)
