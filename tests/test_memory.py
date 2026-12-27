"""Facts the user states about themselves are saved by themselves."""

import asyncio

from anu.agent import memory
from tests.conftest import new_chat, say


def answering(llm, facts: str) -> list:
    asked = []

    async def complete(messages):
        asked.append(messages[-1].content)
        return facts if "keep notes" in messages[0].content else "A title"

    llm.complete = complete
    return asked


async def stored(client, wanted: int = 0) -> list[str]:
    for _ in range(100):
        rows = (await client.get("/api/memories")).json()
        if len(rows) >= wanted > 0:
            break
        await asyncio.sleep(0.01)
    return sorted(m["text"] for m in rows)


async def test_facts_are_saved_without_being_asked(client, llm):
    answering(llm, 'Sure: ["Lives in Pune", "Studies computer science"]')
    await say(client, await new_chat(client), "I live in Pune and study CS")
    assert await stored(client, 2) == ["Lives in Pune", "Studies computer science"]
    await say(client, await new_chat(client), "Dinner ideas?")
    assert "Lives in Pune" in llm.seen[-1][0].content


async def test_only_the_users_own_words_about_themselves_are_read(client, llm):
    asked = answering(llm, '["Something"]')
    await say(client, await new_chat(client), "What is the capital of France?")
    await say(client, await new_chat(client), "> I am a doctor\nWho wrote this?")
    await say(client, await new_chat(client), "I " + "x" * 900)
    await asyncio.sleep(0.1)
    assert await stored(client) == []
    assert not any("<message>" in text for text in asked)


async def test_it_can_be_turned_off(client, llm):
    asked = answering(llm, '["Lives in Pune"]')
    await client.patch("/api/me", json={"auto_memory": False})
    assert (await client.get("/api/me")).json()["auto_memory"] is False
    await say(client, await new_chat(client), "I live in Pune")
    await asyncio.sleep(0.1)
    assert await stored(client) == []
    assert not any("<message>" in text for text in asked)


def test_what_is_never_kept():
    for fact in (
        "Password is tiger123",
        "Card is 4111 1111 1111 1111",
        "Aadhaar 2345 6789 0123",
        "ATM PIN is 4321",
    ):
        assert not memory.keepable(fact, asked_to=True)
    assert not memory.keepable("Has diabetes", asked_to=False)
    assert memory.keepable("Has diabetes", asked_to=True)
    assert memory.keepable("Phone is +91 98765 43210", asked_to=False)
    assert memory.facts_in("no list here") == []
    assert memory.facts_in('[1, "ok then", {"a": 2}]') == ["ok then"]
