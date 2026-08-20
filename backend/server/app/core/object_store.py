"""MinIO 对象存储封装；完整图片、模型原文与报告不进入 PostgreSQL。"""

from __future__ import annotations

import asyncio
import hashlib
import io
from dataclasses import dataclass
from uuid import uuid4

from minio import Minio

from app.config.settings import Settings


@dataclass(frozen=True, slots=True)
class StoredObject:
    object_key: str
    content_type: str
    sha256: str
    size_bytes: int


class ObjectStore:
    def __init__(self, settings: Settings) -> None:
        self.bucket = settings.minio_bucket
        self._client = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            secure=settings.minio_secure,
        )

    async def ensure_bucket(self) -> None:
        exists = await asyncio.to_thread(self._client.bucket_exists, self.bucket)
        if not exists:
            await asyncio.to_thread(self._client.make_bucket, self.bucket)

    async def put_bytes(self, object_key: str, content: bytes, content_type: str) -> StoredObject:
        await self.ensure_bucket()
        await asyncio.to_thread(
            self._client.put_object,
            self.bucket,
            object_key,
            io.BytesIO(content),
            len(content),
            content_type=content_type,
        )
        return StoredObject(
            object_key=object_key,
            content_type=content_type,
            sha256=hashlib.sha256(content).hexdigest(),
            size_bytes=len(content),
        )

    async def get_bytes(self, object_key: str) -> bytes:
        response = await asyncio.to_thread(self._client.get_object, self.bucket, object_key)
        try:
            return await asyncio.to_thread(response.read)
        finally:
            await asyncio.to_thread(response.close)
            await asyncio.to_thread(response.release_conn)

    async def remove(self, object_key: str) -> None:
        await asyncio.to_thread(self._client.remove_object, self.bucket, object_key)

    async def delete_prefix(self, prefix: str) -> None:
        objects = await asyncio.to_thread(
            lambda: list(self._client.list_objects(self.bucket, prefix=prefix, recursive=True))
        )
        for item in objects:
            await self.remove(item.object_name)

    async def healthcheck(self) -> None:
        """执行真实 put/get/delete，而不是只探测端口。"""

        key = f"health/{uuid4()}.txt"
        expected = b"vlmforge-ready"
        await self.put_bytes(key, expected, "text/plain")
        try:
            actual = await self.get_bytes(key)
            if actual != expected:
                raise RuntimeError("MinIO 读回内容不一致")
        finally:
            await self.remove(key)
