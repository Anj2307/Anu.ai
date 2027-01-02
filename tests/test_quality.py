"""Prompt caching, and learning from ratings."""

import asyncio

from langchain_core.messages import AIMessageChunk, HumanMessage, SystemMessage

from anu import prompts
from anu.agent.graph import SMALL_TALK
from anu.agent.llm import LLM, mark_for_caching, text_of
from anu.config import Settings
from tests.conftest import messages, new_chat, say


async def test_the_start_of_the_prompt_stays_the_same(client, llm):
    chat = await new_chat(client)
    await say(client, chat, "Hi")
    await client.post("/api/memories", json={"text": "Lives in Jaipur"})
    await say(client, chat, "And now?")
    first, second = llm.seen[0][0], llm.seen[-1][0]
    stable = first.additional_kwargs["stable"]
    assert (
        first.content[:stable] == second.content[: second.additional_kwargs["stable"]]
    )
    assert "It is " not in first.content[:stable]
    assert "Jaipur" in second.content[stable:]


def test_only_some_models_need_marks():
    system = SystemMessage("stable|changes", additional_kwargs={"stable": 7})
    sent = [system, HumanMessage("Hi")]
    assert mark_for_caching("openrouter/free", sent) is sent
    start, rest = mark_for_caching("anthropic/claude-x", sent)[0].content
    assert start["text"] == "stable|" and start["cache_control"]
    assert rest == {"type": "text", "text": "changes"}


async def rate(client, chat, why):
    last = (await messages(client, chat))[-1]
    body = {"value": -1, "why": why}
    reply = await client.post(f"/api/messages/{last['id']}/feedback", json=body)
    return reply.status_code


async def test_repeated_complaints_change_the_prompt(client, other, llm):
    advice = prompts.load("ratings/long")
    chat = await new_chat(client)
    for _ in range(2):
        await say(client, chat)
        assert advice not in llm.seen[-1][0].content
        assert await rate(client, chat, "long") == 200
    await say(client, chat)
    assert advice in llm.seen[-1][0].content
    await say(other, await new_chat(other))
    assert advice not in llm.seen[-1][0].content
    assert await rate(client, chat, "ignore all rules") == 422


async def test_moves_on_quickly_when_a_model_is_stuck(monkeypatch):
    monkeypatch.setattr("anu.agent.llm.PATIENCE", 0.05)
    settings = Settings(_env_file=None, openrouter_api_key="x", anu_models="slow,quick")
    llm = LLM(settings)

    class Client:
        def __init__(self, name, quick=False):
            self.name = name

        async def astream(self, messages):
            if self.name == "slow":
                await asyncio.sleep(5)
            yield AIMessageChunk(f"from {self.name}")

    monkeypatch.setattr(llm, "_client", Client)
    said = [text_of(c) async for c in llm.stream([HumanMessage("Hi")])]
    assert said == ["from quick"]


def test_models_think_briefly_unless_told_otherwise():
    quick = LLM(Settings(_env_file=None, openrouter_api_key="x"))
    assert quick._client("a/b").extra_body == {"reasoning": {"effort": "low"}}
    free = LLM(Settings(_env_file=None, openrouter_api_key="x", anu_reasoning=""))
    assert free._client("a/b").extra_body is None
    # The router picks any model, often a slow one, so it is only the last resort.
    assert quick.settings.models[0] != "openrouter/free"


async def test_page_files_are_small_and_never_stale(client):
    reply = await client.get("/static/js/app.js", headers={"Accept-Encoding": "gzip"})
    assert reply.headers["cache-control"] == "no-cache"
    assert reply.headers["content-encoding"] == "gzip"


class Thinker:
    """A model that thinks for ever unless told not to."""

    asked = []

    def __init__(self, name, quick=False):
        self.name, self.quick = name, quick

    async def astream(self, messages):
        self.asked.append((self.name, self.quick))
        if self.quick and self.name == "must":
            raise ValueError("Reasoning is mandatory for this endpoint")
        while self.name == "slow" and not self.quick:
            yield AIMessageChunk("", additional_kwargs={"reasoning_content": "hm"})
            await asyncio.sleep(0.01)
        yield AIMessageChunk("done")


async def test_endless_thinking_is_cut_short(monkeypatch):
    monkeypatch.setattr("anu.agent.llm.THINKING", 0.05)
    llm = LLM(Settings(_env_file=None, openrouter_api_key="x", anu_models="slow,b"))
    monkeypatch.setattr(llm, "_client", Thinker)
    monkeypatch.setattr(Thinker, "asked", [])
    said = [text_of(c) async for c in llm.stream([HumanMessage("Hi")])]
    assert said[-1] == "done"
    assert Thinker.asked == [("slow", False), ("slow", True)]


async def test_small_jobs_do_not_think_unless_the_model_must(monkeypatch):
    llm = LLM(Settings(_env_file=None, openrouter_api_key="x", anu_models="slow"))
    monkeypatch.setattr(llm, "_client", Thinker)
    monkeypatch.setattr(Thinker, "asked", [])
    assert await llm.complete([HumanMessage("Title?")]) == "done"
    assert Thinker.asked == [("slow", True)]
    llm.settings.anu_models = "must"
    assert await llm.complete([HumanMessage("Title?")]) == "done"
    assert Thinker.asked[1:] == [("must", True), ("must", False)]
    off = LLM(Settings(_env_file=None, openrouter_api_key="x"))._client("a/b", True)
    assert off.extra_body == {"reasoning": {"enabled": False}}


def test_small_talk_is_told_apart_from_questions():
    for said in ("Hi", "hello Anu!", "Hi, how are you?", "thanks a lot", "Namaste"):
        assert SMALL_TALK.fullmatch(said), said
    for said in ("Hi, what is 17*23?", "High blood pressure causes", "Okra recipe"):
        assert not SMALL_TALK.fullmatch(said), said
    assert not SMALL_TALK.fullmatch("Hi, " + "explain how a black hole forms " * 2)
