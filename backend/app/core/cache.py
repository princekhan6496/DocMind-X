"""
Redis/Upstash cache abstraction.
Supports Upstash REST API (preferred for managed Redis) or standard redis-py.
"""
from __future__ import annotations

import json
from typing import Any

from app.core.config import get_settings

settings = get_settings()

_client: Any = None


def _get_client() -> Any:
    global _client
    if _client is not None:
        return _client

    if settings.UPSTASH_REDIS_REST_URL and settings.UPSTASH_REDIS_REST_TOKEN:
        from upstash_redis import Redis as UpstashRedis
        _client = UpstashRedis(
            url=settings.UPSTASH_REDIS_REST_URL,
            token=settings.UPSTASH_REDIS_REST_TOKEN,
        )
    elif settings.REDIS_URL:
        import redis
        _client = redis.from_url(settings.REDIS_URL, decode_responses=True)
    else:
        # In-memory fallback for development without Redis
        _client = _InMemoryFallback()

    return _client


class _InMemoryFallback:
    """Simple in-memory dict as a dev fallback when no Redis is configured."""

    def __init__(self):
        self._store: dict[str, tuple[Any, float | None]] = {}

    def get(self, key: str) -> Any:
        import time
        entry = self._store.get(key)
        if entry is None:
            return None
        value, expiry = entry
        if expiry and time.time() > expiry:
            del self._store[key]
            return None
        return value

    def set(self, key: str, value: Any, ex: int | None = None) -> None:
        import time
        expiry = time.time() + ex if ex else None
        self._store[key] = (value, expiry)

    def delete(self, key: str) -> None:
        self._store.pop(key, None)

    def incr(self, key: str) -> int:
        val = int(self._store.get(key, (0, None))[0] or 0) + 1
        self._store[key] = (val, None)
        return val

    def expire(self, key: str, seconds: int) -> None:
        import time
        if key in self._store:
            val, _ = self._store[key]
            self._store[key] = (val, time.time() + seconds)


def cache_get(key: str) -> Any:
    raw = _get_client().get(key)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return raw


def cache_set(key: str, value: Any, ttl_seconds: int = 300) -> None:
    _get_client().set(key, json.dumps(value), ex=ttl_seconds)


def cache_delete(key: str) -> None:
    _get_client().delete(key)


def rate_limit_check(key: str, limit: int, window_seconds: int = 60) -> bool:
    """Returns True if allowed, False if rate-limited."""
    client = _get_client()
    count = client.incr(key)
    if count == 1:
        client.expire(key, window_seconds)
    return count <= limit
