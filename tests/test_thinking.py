"""What the user can unfold above a reply: the model's thoughts and its tools."""

from langchain_core.messages import AIMessageChunk

from anu.agent.llm import ChatModel, thought_of
from tests.conftest import messages, new_chat, say


def test_reasoning_is_read_from_the_provider():
    model = ChatModel(model="m", api_key="x")

    def read(delta):
        chunk = {"choices": [{"delta": delta, "finish_reason": None}]}
        made = model._convert_chunk_to_generation_chunk(chunk, AIMessageChunk, None)
        return made.message

    # OpenRouter says "reasoning", some other providers "reasoning_content".
    first = read({"role": "assistant", "content": "", "reasoning": "14:35 plus "})
    second = read({"content": None, "reasoning_content": "3h50"})
    assert thought_of(first + second) == "14:35 plus 3h50"
    answer = read({"content": "18:25", "reasoning": None})
    assert answer.content == "18:25" and thought_of(answer) == ""
    assert model._convert_chunk_to_generation_chunk(
        {"choices": []}, AIMessageChunk, None
    )


async def test_thoughts_and_tools_are_shown_in_order(client, llm):
    llm.thoughts = [["\n", "I should ", "calculate."], ["That is 60."]]
    llm.script = [[("calculator", {"expression": "(12+8)*3"})], "It is 60"]
    chat = await new_chat(client)
    events = await say(client, chat, "(12+8)*3?")
    thoughts = [(e["text"], e["new"]) for e in events if e["type"] == "thought"]
    assert thoughts == [
        ("I should ", True),
        ("calculate.", False),
        ("That is 60.", True),
    ]
    last = (await messages(client, chat))[-1]
    assert last["trail"] == [
        {"thought": "I should calculate."},
        {"step": "Calculating", "detail": "(12+8)*3"},
        {"thought": "That is 60."},
    ]
    assert last["content"] == "It is 60" and last["seconds"] >= 0


async def test_thoughts_stay_private(client, app, llm):
    llm.thoughts = [["The user lives in Pune."]]
    chat = await new_chat(client)
    await say(client, chat)
    await say(client, chat, "And now?")
    assert "Pune" not in str(llm.seen[-1])  # not sent back to the model
    link = (await client.post(f"/api/chats/{chat}/share")).json()["share_id"]
    shared = await client.get(f"/api/shared/{link}")
    assert shared.status_code == 200 and "Pune" not in shared.text


async def test_thoughts_alone_are_not_an_answer(client, llm):
    llm.thoughts, llm.script = [["Hmm."]], [""]
    chat = await new_chat(client)
    await say(client, chat)
    last = (await messages(client, chat))[-1]
    assert last["error"] and last["trail"] == [{"thought": "Hmm."}]
