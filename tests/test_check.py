"""A second opinion on a reply, from another model."""

import json

import pytest

from anu.agent.check import pick, read
from anu.agent.llm import LLMError
from tests.conftest import new_chat, say


async def last(client, chat):
    return (await client.get(f"/api/chats/{chat}")).json()["messages"][-1]


async def test_a_check_is_kept_with_the_reply(client, other, llm):
    chat = await new_chat(client)
    llm.script = ["The capital of Australia is Sydney."]
    await say(client, chat, "Capital of Australia?")
    reply = await last(client, chat)
    said = {"verdict": "wrong", "points": ["It is Canberra, not Sydney."]}
    llm.script = [f"Here you go: {json.dumps(said)}"]
    path = f"/api/messages/{reply['id']}/check"
    assert (await other.post(path)).status_code == 404
    found = (await client.post(path)).json()
    assert found["verdict"] == "wrong" and found["points"] == said["points"]
    assert (await last(client, chat))["check"] == found
    asked = llm.seen[-1][-1].content
    assert "Capital of Australia?" in asked and "is Sydney" in asked
    # An unusable reply is an error, never a made-up verdict.
    llm.script = ["I think it is fine"]
    assert (await client.post(path)).status_code == 503
    assert (await last(client, chat))["check"] == found


async def test_only_answers_can_be_checked(client):
    chat = await new_chat(client)
    await say(client, chat, "Hi")
    question = (await client.get(f"/api/chats/{chat}")).json()["messages"][0]["id"]
    assert (await client.post(f"/api/messages/{question}/check")).status_code == 400


def test_another_model_than_the_one_that_answered_is_picked():
    shared = ["openrouter/free", "a/one:free", "b/two:free"]
    assert pick(shared, "a/one") == "b/two:free"
    assert pick(shared, "openrouter/free") == "a/one:free"
    assert pick(["openai:gpt-9", *shared], "gpt-9") == "a/one:free"
    assert pick(["openrouter/free"], "x") == "openrouter/free"
    assert pick([], "x") is None


@pytest.mark.parametrize(
    "reply", ["", "{}", '{"verdict": "wrong"}', '{"verdict": "great", "points": ["x"]}']
)
def test_unclear_verdicts_are_refused(reply):
    with pytest.raises(LLMError):
        read(reply)
