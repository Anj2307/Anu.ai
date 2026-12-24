"""Rate limits and admission control, so overload is refused instead of crashing."""

import asyncio
import time
from collections import Counter
from contextlib import asynccontextmanager

from fastapi import HTTPException


async def rate_limit(cache, name: str, who: str, limit: int, window: int = 60):
    bucket = int(time.time() // window)
    count = await cache.incr(f"rate:{name}:{who}:{bucket}", window)
    if count > limit:
        wait = int(window - time.time() % window) + 1
        raise HTTPException(
            429,
            "Too many requests. Please slow down.",
            headers={"Retry-After": str(wait)},
        )


class Overloaded(Exception):
    pass


class Gate:
    """At most `limit` runs at once, a short queue behind them, then refusal."""

    def __init__(self, limit: int, queue: int, wait: float, per_user: int = 3):
        self._slots = asyncio.Semaphore(limit)
        self._queue = queue
        self._wait = wait
        self._per_user = per_user
        self._users: Counter[str] = Counter()
        self.running = self.waiting = 0

    @asynccontextmanager
    async def enter(self, user_id: str):
        if self._users[user_id] >= self._per_user:
            raise Overloaded("You already have several chats running. Wait for one.")
        if self.waiting >= self._queue:
            raise Overloaded("Anu is very busy right now. Please try again shortly.")
        self._users[user_id] += 1
        try:
            self.waiting += 1
            try:
                await asyncio.wait_for(self._slots.acquire(), self._wait)
            except TimeoutError:
                raise Overloaded("Anu is very busy right now. Please try again.")
            finally:
                self.waiting -= 1
            self.running += 1
            try:
                yield
            finally:
                self.running -= 1
                self._slots.release()
        finally:
            self._users[user_id] -= 1
            if not self._users[user_id]:
                del self._users[user_id]
