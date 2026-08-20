"""Redis 实时通知、取消信号与 readiness 封装。"""

from __future__ import annotations

from uuid import uuid4

from redis.asyncio import Redis


class RedisCoordinator:
    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    @staticmethod
    def event_channel(run_id: str) -> str:
        return f"vlmforge:runs:{run_id}:events"

    @staticmethod
    def cancel_key(run_id: str) -> str:
        return f"vlmforge:runs:{run_id}:cancelled"

    async def publish_event(self, run_id: str, sequence: int) -> None:
        await self.redis.publish(self.event_channel(run_id), str(sequence))

    async def request_cancel(self, run_id: str) -> None:
        await self.redis.set(self.cancel_key(run_id), "1", ex=24 * 60 * 60)

    async def is_cancelled(self, run_id: str) -> bool:
        return bool(await self.redis.exists(self.cancel_key(run_id)))

    async def healthcheck(self) -> None:
        """执行真实写读删，并验证 PING。"""

        if not await self.redis.ping():
            raise RuntimeError("Redis PING 失败")
        key = f"vlmforge:health:{uuid4()}"
        await self.redis.set(key, "ready", ex=30)
        try:
            if await self.redis.get(key) != b"ready":
                raise RuntimeError("Redis 读回内容不一致")
        finally:
            await self.redis.delete(key)
