"""Redis-backed feature cache with an in-process LRU fallback.

Uses redis.asyncio with a connection pool when Redis is reachable; otherwise
degrades to a local dict cache so the platform still runs (and the code path
stays identical for benchmarks). Hit/miss counters feed the admin dashboard.
"""

from __future__ import annotations

import json
import time
from collections import OrderedDict

try:
    import redis.asyncio as aioredis
except ImportError:  # pragma: no cover
    aioredis = None

CACHE_TTL_SECONDS = 3600
LOCAL_CACHE_MAX = 50_000


class FeatureCache:
    def __init__(self, redis_url: str = "redis://localhost:6379/0") -> None:
        self.redis_url = redis_url
        self.redis = None
        self.backend = "in-memory"
        self._local: OrderedDict[str, tuple[float, str]] = OrderedDict()
        self.hits = 0
        self.misses = 0

    async def connect(self) -> None:
        if aioredis is None:
            return
        try:
            pool = aioredis.ConnectionPool.from_url(
                self.redis_url, max_connections=50, decode_responses=True,
                socket_connect_timeout=0.5, socket_timeout=0.2,
            )
            client = aioredis.Redis(connection_pool=pool)
            await client.ping()
            self.redis = client
            self.backend = "redis"
        except Exception:
            self.redis = None
            self.backend = "in-memory"

    async def close(self) -> None:
        if self.redis is not None:
            await self.redis.aclose()

    async def get(self, key: str) -> dict | None:
        if self.redis is not None:
            try:
                raw = await self.redis.get(key)
            except Exception:
                raw = None  # never let a cache blip fail a checkout
            if raw is not None:
                self.hits += 1
                return json.loads(raw)
            self.misses += 1
            return None
        entry = self._local.get(key)
        if entry is not None and entry[0] > time.monotonic():
            self._local.move_to_end(key)
            self.hits += 1
            return json.loads(entry[1])
        self.misses += 1
        return None

    async def set(self, key: str, value: dict) -> None:
        raw = json.dumps(value)
        if self.redis is not None:
            try:
                await self.redis.set(key, raw, ex=CACHE_TTL_SECONDS)
                return
            except Exception:
                pass
        self._local[key] = (time.monotonic() + CACHE_TTL_SECONDS, raw)
        self._local.move_to_end(key)
        while len(self._local) > LOCAL_CACHE_MAX:
            self._local.popitem(last=False)

    @property
    def hit_ratio(self) -> float:
        total = self.hits + self.misses
        return self.hits / total if total else 0.0
