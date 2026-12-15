"""Redis integration: login rate limiting, analytics cache and run-event pub/sub.

Redis is optional for local development. If it is unreachable the platform degrades to in-process
equivalents and /api/health reports `redis: unavailable` so the degradation is visible.
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from typing import Any

from .config import settings
from .logging_config import log

_client = None
_last_attempt = 0.0
_memory_counters: dict[str, list[float]] = defaultdict(list)
_memory_cache: dict[str, tuple[float, str]] = {}


async def get_redis():
    """Return a connected client or None. Reconnection is attempted at most every 15 seconds."""
    global _client, _last_attempt
    if not settings.redis_url:
        return None
    if _client is not None:
        return _client
    if time.monotonic() - _last_attempt < 15:
        return None
    _last_attempt = time.monotonic()
    import redis.asyncio as redis

    candidate = redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=1.5, socket_timeout=1.5)
    try:
        await candidate.ping()
    except Exception as exc:  # noqa: BLE001 - any connection failure means "degrade"
        log.warning("redis.unavailable", error=str(exc))
        await candidate.aclose()
        return None
    _client = candidate
    log.info("redis.connected")
    return _client


async def _drop_client() -> None:
    global _client
    if _client is not None:
        try:
            await _client.aclose()
        finally:
            _client = None


async def ping() -> str:
    client = await get_redis()
    if client is None:
        return "unavailable" if settings.redis_url else "disabled"
    try:
        await client.ping()
        return "ok"
    except Exception:  # noqa: BLE001
        await _drop_client()
        return "unavailable"


async def hit_rate_limit(key: str, limit: int, window_seconds: int = 60) -> bool:
    """Fixed-window counter. Returns True when the caller is over the limit."""
    client = await get_redis()
    if client is not None:
        try:
            bucket = f"relayops:rl:{key}:{int(time.time() // window_seconds)}"
            count = await client.incr(bucket)
            if count == 1:
                await client.expire(bucket, window_seconds)
            return count > limit
        except Exception:  # noqa: BLE001
            await _drop_client()
    now = time.monotonic()
    hits = [t for t in _memory_counters[key] if now - t < window_seconds]
    hits.append(now)
    _memory_counters[key] = hits
    return len(hits) > limit


async def cache_get(key: str) -> Any | None:
    client = await get_redis()
    if client is not None:
        try:
            raw = await client.get(f"relayops:cache:{key}")
            return json.loads(raw) if raw else None
        except Exception:  # noqa: BLE001
            await _drop_client()
    entry = _memory_cache.get(key)
    if entry and entry[0] > time.monotonic():
        return json.loads(entry[1])
    return None


async def cache_set(key: str, value: Any, ttl: int = 30) -> None:
    raw = json.dumps(value, default=str)
    client = await get_redis()
    if client is not None:
        try:
            await client.set(f"relayops:cache:{key}", raw, ex=ttl)
            return
        except Exception:  # noqa: BLE001
            await _drop_client()
    _memory_cache[key] = (time.monotonic() + ttl, raw)


async def invalidate_org(org_id: int) -> None:
    client = await get_redis()
    if client is not None:
        try:
            keys = [k async for k in client.scan_iter(match=f"relayops:cache:analytics:{org_id}:*")]
            if keys:
                await client.delete(*keys)
        except Exception:  # noqa: BLE001
            await _drop_client()
    for key in [k for k in _memory_cache if k.startswith(f"analytics:{org_id}:")]:
        _memory_cache.pop(key, None)


async def publish_run_event(org_id: int, payload: dict[str, Any]) -> None:
    client = await get_redis()
    if client is None:
        return
    try:
        await client.publish(f"relayops:org:{org_id}:runs", json.dumps(payload, default=str))
    except Exception:  # noqa: BLE001
        await _drop_client()


async def close() -> None:
    await _drop_client()
