import asyncio
import types

import fakeredis
import httpx
import pytest
from fastapi import HTTPException
from langchain_core.messages import AIMessageChunk
from openai import APIConnectionError

from anu.agent.llm import LLM, LLMError
from anu.agent.tools import ToolError, calculate
from anu.core.cache import Cache
from anu.core.limits import Gate, Overloaded, rate_limit


@pytest.mark.parametrize("redis", [False, True])
async def test_cache_loads_once_and_counts(redis):
    cache = Cache(client=fakeredis.FakeAsyncRedis() if redis else None)
    loads = 0

    async def load():
        nonlocal loads
        loads += 1
        await asyncio.sleep(0.02)
        return {"n": 1}

    values = await asyncio.gather(*(cache.get_or_set("k", 60, load) for _ in range(20)))
    assert values == [{"n": 1}] * 20 and loads == 1
    await rate_limit(cache, "x", "me", 2)
    await rate_limit(cache, "x", "me", 2)
    with pytest.raises(HTTPException):
        await rate_limit(cache, "x", "me", 2)


async def test_cache_survives_redis_going_down():
    class Down:
        async def get(self, key):
            raise ConnectionError

    cache = Cache(client=Down())
    assert await cache.get("k") is None
    await cache.set("k", 1, 60)
    assert await cache.get("k") == 1


async def test_gate_limits_and_recovers():
    gate = Gate(limit=2, queue=1, wait=0.05)
    release = asyncio.Event()

    async def hold(user):
        async with gate.enter(user):
            await release.wait()

    held = [asyncio.create_task(hold(u)) for u in "ab"]
    await asyncio.sleep(0.01)
    with pytest.raises(Overloaded):
        await hold("c")
    release.set()
    await asyncio.gather(*held)
    await hold("d")
    assert gate.running == gate.waiting == 0 and not gate._users


class Model:
    def __init__(self, chunks):
        self.chunks = chunks

    async def astream(self, messages):
        for chunk in self.chunks:
            if isinstance(chunk, Exception):
                raise chunk
            yield AIMessageChunk(content=chunk)


def make_llm(**models):
    settings = types.SimpleNamespace(
        openrouter_api_key="x", models=list(models), vision_models=["v"]
    )
    llm = LLM(settings)
    llm._clients = {name: Model(chunks) for name, chunks in models.items()}
    llm._client = lambda name, quick: llm._clients[name]
    return llm


async def test_failing_or_empty_model_falls_back():
    llm = make_llm(a=[RuntimeError("down")], b=[""], c=["hi"])
    assert await llm.complete([]) == "hi"
    assert llm._order(None, False)[0] == "c"  # the others are resting


async def test_dropped_connection_is_tried_again(monkeypatch):
    monkeypatch.setattr("anu.agent.llm.RECONNECT", (0, 0))
    drop = APIConnectionError(request=httpx.Request("POST", "http://x"))

    class Flaky(Model):
        async def astream(self, messages):
            self.chunks.append(1)
            if len(self.chunks) < self.good:
                raise drop
            yield AIMessageChunk(content="hi")

    llm = make_llm(a=[])
    model = llm._clients["a"] = Flaky([])
    model.good = 3
    assert await llm.complete([]) == "hi" and not llm._resting
    model.good = 99
    with pytest.raises(LLMError, match="internet"):
        await llm.complete([])
    assert len(model.chunks) == 3 + 3


async def test_no_silent_restart_after_text_was_shown():
    llm = make_llm(a=["par", RuntimeError("cut")], b=["other"])
    with pytest.raises(LLMError):
        await llm.complete([])


def test_calculator():
    assert calculate("2 + 3 * (4 - 1) ** 2") == 29
    for bad in ("__import__('os')", "9**9**9", "1/0", "a+1", "2 +"):
        with pytest.raises(ToolError):
            calculate(bad)
