"""Cache with TTLs, counters and request coalescing.

Uses Redis when REDIS_URL is set so several app processes share it. If Redis goes
down the app keeps working from per-process memory.
"""

import asyncio
import json
import logging
import time
from collections import OrderedDict

log = logging.getLogger(__name__)


class MemoryStore:
    def __init__(self, max_items: int = 5000):
        self.max_items = max_items
        self._data: OrderedDict[str, tuple[float, object]] = OrderedDict()

    async def get(self, key):
        entry = self._data.get(key)
        if entry is None:
            return None
        if entry[0] < time.monotonic():
            del self._data[key]
            return None
        self._data.move_to_end(key)
        return entry[1]

    async def set(self, key, value, ttl):
        self._data[key] = (time.monotonic() + ttl, value)
        self._data.move_to_end(key)
        while len(self._data) > self.max_items:
            self._data.popitem(last=False)

    async def incr(self, key, ttl):
        entry = self._data.get(key)
        if entry is None or entry[0] < time.monotonic():
            await self.set(key, 1, ttl)
            return 1
        self._data[key] = (entry[0], entry[1] + 1)
        return entry[1] + 1


class RedisStore:
    def __init__(self, client):
        self.client = client

    async def get(self, key):
        raw = await self.client.get(key)
        return None if raw is None else json.loads(raw)

    async def set(self, key, value, ttl):
        await self.client.set(key, json.dumps(value), px=int(ttl * 1000))

    async def incr(self, key, ttl):
        async with self.client.pipeline(transaction=True) as pipe:
            pipe.set(key, 0, px=int(ttl * 1000), nx=True)
            pipe.incr(key)
            return (await pipe.execute())[1]


class Cache:
    def __init__(self, redis_url: str = "", client=None):
        self._memory = MemoryStore()
        # Counters live apart so cached values can never evict a rate limit.
        self._counters = MemoryStore(max_items=50_000)
        self._redis = None
        self._redis_down_until = 0.0
        self._flights: dict[str, asyncio.Future] = {}
        self.hits = self.misses = 0
        if redis_url and client is None:
            from redis.asyncio import from_url

            client = from_url(redis_url, socket_timeout=0.5, socket_connect_timeout=0.5)
        if client is not None:
            self._redis = RedisStore(client)

    async def _call(self, op, fallback, *args):
        if self._redis and time.monotonic() >= self._redis_down_until:
            try:
                return await getattr(self._redis, op)(*args)
            except Exception as exc:
                self._redis_down_until = time.monotonic() + 10
                log.warning("Redis unavailable, using local memory: %s", exc)
        return await getattr(fallback, op)(*args)

    async def get(self, key):
        return await self._call("get", self._memory, key)

    async def set(self, key, value, ttl):
        await self._call("set", self._memory, key, value, ttl)

    async def incr(self, key, ttl):
        return await self._call("incr", self._counters, key, ttl)

    async def get_or_set(self, key, ttl, load):
        """Return the cached value, or load it once however many callers wait."""
        value = await self.get(key)
        if value is not None:
            self.hits += 1
            return value
        if key in self._flights:
            return await asyncio.shield(self._flights[key])
        self.misses += 1
        # A separate task, so one caller being cancelled does not fail the others.
        flight = asyncio.ensure_future(self._load(key, ttl, load))
        self._flights[key] = flight
        flight.add_done_callback(lambda _: self._flights.pop(key, None))
        return await asyncio.shield(flight)

    async def _load(self, key, ttl, load):
        value = await load()
        if value is not None:
            await self.set(key, value, ttl)
        return value

    async def close(self):
        if self._redis:
            await self._redis.client.aclose()
