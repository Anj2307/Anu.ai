"""Counting tokens, and sending fewer of them."""

from langchain_core.messages import AIMessage, HumanMessage

from anu.agent import budget
from anu.services import usage
from tests.conftest import new_chat, say, signed_in

TOOLS = (
    "calculator web_search weather stock_price product_prices booking_link "
    "create_artifact create_image make_quiz create_task show_images"
).split()


def sent(*said) -> set[str]:
    return budget.needed(TOOLS, [HumanMessage(text) for text in said])


def test_a_greeting_sends_almost_nothing():
    assert sent("Hi, how are you?") == {"calculator", "web_search"}


def test_a_request_gets_its_tools():
    assert "weather" in sent("Will it rain in Pune?")
    assert "make_quiz" in sent("Quiz me on biology")
    assert "create_artifact" in sent("Write my resume as a PDF")
    assert "booking_link" in sent("book a bus to Jaipur")
    # A short follow-up keeps what the earlier message asked for.
    assert "booking_link" in sent("book a bus to Jaipur", "yes, do it")


def test_in_doubt_everything_is_sent():
    assert sent("\u092e\u094c\u0938\u092e \u092c\u0924\u093e\u0913") == set(TOOLS)
    call = {"id": "1", "name": "create_image", "args": {}}
    again = [HumanMessage("hm"), AIMessage("", tool_calls=[call])]
    assert "create_image" in budget.needed(TOOLS, again)


async def test_the_model_is_sent_fewer_tools(client, llm):
    await say(client, await new_chat(client), "Hello there")
    assert set(llm.tools[-1]) == {"calculator", "remember"}


async def test_tokens_are_counted_for_each_person(app, client):
    me = (await client.get("/api/usage")).json()
    assert me["week"]["total"] == 0 and len(me["days"]) == 7 and me["last"] is None
    async with app.state.services.db.read() as s:
        from sqlalchemy import select

        from anu.core.db import User

        user = await s.scalar(select(User.id).where(User.email == "a@example.com"))
    usage.OWNER.set(user)
    tokens = {"input_tokens": 1000, "output_tokens": 200}
    cached = {"input_token_details": {"cache_read": 600}}
    await usage.record(app.state.services.db, "some/model", tokens | cached)
    usage.PURPOSE.set("title")
    await usage.record(app.state.services.db, "some/model", tokens)
    usage.OWNER.set("")
    await usage.record(app.state.services.db, "some/model", tokens)  # nobody's
    got = (await client.get("/api/usage")).json()
    assert got["today"] == got["days"][-1]
    assert got["week"] == {
        "requests": 2,
        "input": 2000,
        "output": 400,
        "cached": 600,
        "total": 2400,
    }
    assert {p["name"] for p in got["by_purpose"]} == {"reply", "title"}
    async with signed_in(app, "other@example.com") as other:
        assert (await other.get("/api/usage")).json()["week"]["total"] == 0
