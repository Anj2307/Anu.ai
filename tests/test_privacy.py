"""Private details never reach the model, and the user still sees them."""

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk, SystemMessage
from sqlalchemy import select

from anu.agent.llm import LLM, text_of
from anu.core.db import Memory
from anu.core.privacy import SHIELD, Restorer, Shield
from tests.conftest import new_chat, say

PHONE, EMAIL = "9876543210", "ravi@example.com"


class Echo(LLM):
    """A real LLM up to the point where the request would leave the computer."""

    record = None

    def __init__(self, settings):
        super().__init__(settings)
        self.sent, self.replies = [], []

    async def _try_models(self, messages, tools, model, vision):
        self.sent.append(messages)
        for piece in self.replies.pop(0) if self.replies else ["Fine."]:
            yield (
                piece
                if not isinstance(piece, str)
                else AIMessageChunk(content=piece, id=f"r{len(self.sent)}")
            )


@pytest.fixture
def llm(settings):
    return Echo(settings)


def test_what_is_hidden():
    shield = Shield()
    text = (
        f"Call {PHONE} or mail {EMAIL}. Card 4111 1111 1111 1111, PAN ABCDE1234F, "
        "Aadhaar 2345 6789 0123, key sk-or-v1-abcdefghijklmnop1234. Not 4111 1111 "
        "1111 1112 or the year 2026."
    )
    hidden = shield.hide(text)
    for secret in (PHONE, EMAIL, "1111 1111 1111 1111", "ABCDE1234F", "6789", "sk-or"):
        assert secret not in hidden
    assert "[EMAIL_1]. Card [CARD_1]" in hidden and "1112 or the year 2026" in hidden
    assert shield.restore(hidden) == text
    assert shield.hide(f"again {PHONE}") == "again [PHONE_1]"
    assert "1 phone number" in shield.summary()


def test_restoring_a_reply_that_arrives_in_pieces():
    shield = Shield()
    shield.hide(PHONE)
    restorer = Restorer(shield)
    pieces = ["Ring [PH", "ONE", "_1", "] now, see list[", "0] and [A"]
    got = [restorer.chunk(AIMessageChunk(content=p)).content for p in pieces]
    assert not any("[PH" in g for g in got)
    whole = "".join(got) + restorer.rest().content
    assert whole == f"Ring {PHONE} now, see list[0] and [A"


def test_tool_calls_get_the_real_values():
    shield = Shield()
    shield.hide(PHONE)
    restorer, whole = Restorer(shield), None
    for i, args in enumerate(['{"expression": "[PHO', 'NE_1] / 2"}']):
        call = {"index": 0, "args": args, "name": None, "id": None}
        if i == 0:
            call |= {"name": "calculator", "id": "c"}
        chunk = restorer.chunk(AIMessageChunk(content="", tool_call_chunks=[call]))
        whole = chunk if whole is None else whole + chunk
    assert whole.tool_calls[0]["args"] == {"expression": f"{PHONE} / 2"}


def test_the_unchanging_start_keeps_its_place():
    head = f"Rules. Phone: {PHONE}"
    first = SystemMessage(head + " Now: 5 pm", additional_kwargs={"stable": len(head)})
    call = {"id": "c", "name": "calculator", "args": {"expression": PHONE}}
    out = Shield().hide_messages([first, AIMessage("", tool_calls=[call])])
    stable = out[0].additional_kwargs["stable"]
    assert out[0].content[:stable] == "Rules. Phone: [PHONE_1]"
    assert "stand for private details" in out[0].content
    assert out[1].tool_calls[0]["args"] == {"expression": "[PHONE_1]"}
    assert first.content.startswith(head)  # the original is untouched


async def test_a_whole_reply(app, client, llm):
    chat = await new_chat(client)
    llm.replies = [["Sure, I will use [PHONE", "_1] and [EMAIL_1]."]]
    events = await say(client, chat, f"I am Ravi, {PHONE}, {EMAIL}. Write it down")
    shown = "".join(e["text"] for e in events if e["type"] == "token")
    assert shown == f"Sure, I will use {PHONE} and {EMAIL}."
    reply = (await client.get(f"/api/chats/{chat}")).json()["messages"][-1]
    assert reply["content"] == shown
    assert reply["hidden"] == ["1 email address", "1 phone number"]
    await app.state.services.runs.close()  # titles and memory use the model too
    sent = "".join(text_of(m) for call in llm.sent for m in call)
    assert PHONE not in sent and EMAIL not in sent
    async with app.state.services.db.read() as s:
        assert "[PHONE" not in "".join(await s.scalars(select(Memory.text)))


async def test_it_can_be_switched_off(client, llm):
    assert (await client.get("/api/me")).json()["shield"] is True
    await client.patch("/api/me", json={"shield": False})
    chat = await new_chat(client)
    await say(client, chat, f"My number is {PHONE}")
    assert PHONE in text_of(llm.sent[0][-1])
    reply = (await client.get(f"/api/chats/{chat}")).json()["messages"][-1]
    assert reply["hidden"] == []
    assert SHIELD.get() is None
