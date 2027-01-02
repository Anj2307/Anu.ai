import asyncio

import pytest

from anu.agent.llm import LLMError
from anu.core.db import Conversation
from tests.conftest import messages, new_chat, say


async def test_reply_is_streamed_saved_and_titled(client):
    chat = await new_chat(client)
    events = await say(client, chat, "What is Python?")
    text = "".join(e["text"] for e in events if e["type"] == "token")
    assert text.strip() == "Hello from Anu"
    assert events[-1]["type"] == "done"
    assert [m["role"] for m in await messages(client, chat)] == ["user", "assistant"]
    for _ in range(50):
        title = (await client.get(f"/api/chats/{chat}")).json()["title"]
        if title == "A short title":
            return
        await asyncio.sleep(0.02)
    pytest.fail(f"title was {title!r}")


async def test_history_reaches_the_model(client, llm):
    chat = await new_chat(client)
    await say(client, chat, "My dog is Bruno")
    await say(client, chat, "What is his name?")
    sent = [m.content for m in llm.seen[-1]]
    assert "My dog is Bruno" in sent and "Hello from Anu" in sent


async def test_regenerate_replaces_the_answer(client, llm):
    chat = await new_chat(client)
    await say(client, chat, "Joke?")
    llm.default = "Second try"
    await say(client, chat, "", action="regenerate")
    saved = await messages(client, chat)
    assert [m["content"] for m in saved] == ["Joke?", "Second try"]


async def test_edit_drops_everything_after(client):
    chat = await new_chat(client)
    await say(client, chat, "One")
    await say(client, chat, "Two")
    first = (await messages(client, chat))[0]
    await say(client, chat, "Changed", action="edit", message_id=first["id"])
    saved = await messages(client, chat)
    assert [m["content"] for m in saved] == ["Changed", "Hello from Anu"]


async def test_stop_keeps_the_partial_reply(client, llm):
    llm.default, llm.delay = "word " * 500, 0.03
    chat = await new_chat(client)
    running = asyncio.create_task(say(client, chat))
    await asyncio.sleep(0.3)
    # A second message while one is running is refused.
    busy = await client.post(f"/api/chats/{chat}/run", json={"text": "again"})
    assert busy.status_code == 409
    await client.post(f"/api/chats/{chat}/stop")
    await asyncio.wait_for(running, 3)
    last = (await messages(client, chat))[-1]
    assert last["stopped"] and last["content"].startswith("word")
    llm.default, llm.delay = "Fine", 0
    assert (await say(client, chat))[-1]["message"]["content"] == "Fine"


async def test_abandoned_lease_expires(app, client):
    chat = await new_chat(client)
    async with app.state.services.db.write() as s:
        row = await s.get(Conversation, chat)
        row.busy_token, row.busy_until = "dead process", 1.0
    assert (await say(client, chat))[-1]["type"] == "done"


async def test_model_error_is_shown_and_saved(client, llm):
    llm.script = [LLMError("The model is rate limited right now.")]
    chat = await new_chat(client)
    events = await say(client, chat)
    assert {"type": "error", "text": "The model is rate limited right now."} in events
    assert "rate limited" in (await messages(client, chat))[-1]["error"]


async def test_tool_call_loop(client, llm):
    llm.script = [[("calculator", {"expression": "(12+8)*3"})], "It is 60"]
    chat = await new_chat(client)
    await say(client, chat, "(12+8)*3?")
    assert '"result": 60' in llm.seen[1][-1].content
    last = (await messages(client, chat))[-1]
    assert last["content"] == "It is 60" and last["steps"] == ["Calculating"]


async def test_endless_tool_calls_are_cut_off(client, llm, settings):
    llm.script = [[("calculator", {"expression": "1+1"})]] * 50
    chat = await new_chat(client)
    await say(client, chat)
    assert len(llm.seen) == settings.agent_max_steps
    assert llm.tools[-1] == []


async def test_only_usable_tools_are_offered(client, llm, settings):
    settings.anu_save_tokens = False  # everything usable, not only what is needed
    await say(client, await new_chat(client))
    always = {"calculator", "remember", "create_task"}
    always |= {"stock_price", "weather", "convert_currency", "create_image"}
    always |= {"create_artifact", "booking_link"}
    always |= {"make_post", "write_messages", "give_ideas", "make_slides"}
    always |= {"make_theme"}
    always |= {"make_quiz", "make_flashcards", "make_flowchart", "make_game"}
    assert set(llm.tools[-1]) == always
    assert "no web access" in llm.seen[-1][0].content
    settings.tavily_api_key = settings.serpapi_api_key = "x"
    await say(client, await new_chat(client))
    web = {"web_search", "read_page"}
    prices = {"product_prices", "hotel_prices", "flight_prices"}
    assert set(llm.tools[-1]) == always | web | prices | {"show_images"}


async def test_memory_carries_over_between_chats(client, llm):
    llm.script = [[("remember", {"fact": "Is vegetarian"})], "Noted"]
    await say(client, await new_chat(client), "I am vegetarian")
    await say(client, await new_chat(client), "Dinner ideas?")
    assert "Is vegetarian" in llm.seen[-1][0].content


async def test_long_history_is_summarised(app, client, llm, settings):
    settings.history_char_budget = 2000
    chat = await new_chat(client)
    for i in range(6):
        await say(client, chat, f"{i} " + "x" * 400)
    for _ in range(50):
        async with app.state.services.db.read() as s:
            row = await s.get(Conversation, chat)
        if row.summary:
            break
        await asyncio.sleep(0.02)
    assert row.summary == "A short title" and row.summary_upto > 0
    await say(client, chat, "Next")
    assert "Summary of the earlier part" in llm.seen[-1][0].content


async def test_search_pin_archive_and_paging(client):
    ids = []
    for word in ("mango", "banana", "cherry"):
        ids.append(await new_chat(client))
        await say(client, ids[-1], f"Tell me about {word}")
    found = (await client.get("/api/chats", params={"q": "BANANA"})).json()["chats"]
    assert [c["id"] for c in found] == [ids[1]]
    assert (await client.get("/api/chats", params={"q": "%"})).json()["chats"] == []

    await client.patch(f"/api/chats/{ids[0]}", json={"pinned": True})
    page = (await client.get("/api/chats", params={"limit": 1})).json()
    assert [c["id"] for c in page["chats"]] == [ids[0], ids[2]]
    rest = await client.get(
        "/api/chats", params={"limit": 1, "before": repr(page["next"])}
    )
    assert [c["id"] for c in rest.json()["chats"]] == [ids[1]]

    await client.patch(f"/api/chats/{ids[1]}", json={"archived": True})
    active = (await client.get("/api/chats")).json()["chats"]
    assert ids[1] not in [c["id"] for c in active]


async def test_share_link_is_a_snapshot(app, client):
    chat = await new_chat(client)
    await say(client, chat, "Public part")
    share = (await client.post(f"/api/chats/{chat}/share")).json()["share_id"]
    await say(client, chat, "Private part")
    shown = (await client.get(f"/api/shared/{share}")).json()
    assert [m["content"] for m in shown["messages"]] == [
        "Public part",
        "Hello from Anu",
    ]
    await client.delete(f"/api/chats/{chat}/share")
    assert (await client.get(f"/api/shared/{share}")).status_code == 404


async def test_export(client):
    chat = await new_chat(client)
    await say(client, chat, "Export me")
    reply = await client.get(f"/api/chats/{chat}/export")
    assert "**You**\n\nExport me" in reply.text


async def test_suggested_follow_up_is_kept_out_of_the_reply(client, llm):
    chat = await new_chat(client)
    llm.script = ["Paris is the capital. <next>How many people live there?</next>"]
    events = await say(client, chat, "Capital of France?")
    assert "<" not in "".join(e["text"] for e in events if e["type"] == "token")
    reply = (await client.get(f"/api/chats/{chat}")).json()["messages"][-1]
    assert reply["content"] == "Paris is the capital."
    assert reply["next"] == "How many people live there?"
    # The same word inside an answer about HTML is text like any other.
    llm.script = ["Use <next> here.\nThen save the file."]
    await say(client, chat, "and in HTML?")
    reply = (await client.get(f"/api/chats/{chat}")).json()["messages"][-1]
    assert "<next>" in reply["content"] and reply["next"] == ""
