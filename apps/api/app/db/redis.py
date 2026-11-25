"""Redis client helpers."""

from __future__ import annotations

import asyncio

from redis.asyncio import Redis

from app.core.config import get_settings

_redis: Redis | None = None
_loop_id: int | None = None


def get_redis() -> Redis:
    """Return a Redis client bound to the current event loop."""
    global _redis, _loop_id
    settings = get_settings()
    try:
        loop_id = id(asyncio.get_running_loop())
    except RuntimeError:
        loop_id = None

    if _redis is None or loop_id != _loop_id:
        _redis = Redis.from_url(settings.redis_url, decode_responses=True)
        _loop_id = loop_id
    return _redis


async def close_redis() -> None:
    global _redis, _loop_id
    if _redis is not None:
        try:
            await _redis.aclose()
        except Exception:
            pass
        _redis = None
        _loop_id = None


async def redis_ping() -> bool:
    try:
        client = get_redis()
        return bool(await client.ping())
    except Exception:
        return False
