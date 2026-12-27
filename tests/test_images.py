import base64
import json

import httpx
import pytest

from anu.agent.llm import LLMError
from anu.services import images
from tests.conftest import messages, new_chat, say

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50
DRAW = {"prompt": "A red kite", "shape": "wide"}


@pytest.fixture
def service(monkeypatch):
    """Stands in for both image services. Holds the answer and what was asked."""
    fake = {"free": httpx.Response(200, content=PNG), "asked": []}
    paid = {"data": [{"b64_json": base64.b64encode(PNG).decode()}]}
    fake["paid"] = httpx.Response(200, json=paid)
    real = httpx.AsyncClient

    def handle(request):
        fake["asked"].append(request)
        return fake["paid" if request.method == "POST" else "free"]

    monkeypatch.setattr(
        images.httpx,
        "AsyncClient",
        lambda **kw: real(**{**kw, "transport": httpx.MockTransport(handle)}),
    )
    return fake


async def ask(client, chat, **body):
    reply = await client.post(f"/api/chats/{chat}/run", json=body)
    assert reply.status_code == 200, reply.text
    return (await messages(client, chat))[-1]


async def test_chat_request_makes_an_image(client, llm, service):
    chat = await new_chat(client)
    llm.script = [[("create_image", DRAW)], "Here it is"]
    last = await ask(client, chat, text="Draw a kite")
    card = last["cards"][0]
    file = await client.get(f"/api/files/{card['file']}")
    assert file.content == PNG and file.headers["content-type"] == "image/png"
    assert card["name"] == "A red kite.png" and last["content"] == "Here it is"
    url = service["asked"][0].url
    assert url.path.endswith("/A red kite") and url.params["width"] == "1280"
    assert url.params["private"] == url.params["safe"] == "true"
    found = (await client.get("/api/library?kind=image")).json()["files"]
    assert [f["id"] for f in found] == [card["file"]]


async def test_button_makes_an_image_whatever_the_model_does(client, llm, service):
    chat = await new_chat(client)
    llm.script = [LLMError("down"), "I cannot draw", [("create_image", DRAW)]]
    for prompt in ("a blue boat", "a blue boat", "A red kite"):
        last = await ask(client, chat, text="a blue boat", make="image")
        assert last["cards"][0]["prompt"] == prompt and not last["error"]
        assert last["content"] == "" and llm.tools[-1] == ["create_image"]
    llm.script = ["Still no tool"]
    last = await ask(client, chat, action="regenerate")
    assert last["cards"][0]["prompt"] == "a blue boat"
    await ask(client, chat, text="Thanks")
    assert "calculator" in llm.tools[-1]


async def test_paid_model_changes_the_newest_image(client, llm, service, settings):
    settings.anu_image_model = "some/model"
    chat = await new_chat(client)
    change = {"prompt": "Make it green", "change_last": True}
    llm.script = [[("create_image", change)]]
    last = await ask(client, chat, text="Make it green", make="image")
    assert "no image" in last["error"]
    await ask(client, chat, text="A kite", make="image")
    llm.script = [[("create_image", change)]]
    await ask(client, chat, text="Make it green", make="image")
    first, second = (json.loads(r.content) for r in service["asked"])
    assert first["aspect_ratio"] == "1:1" and "input_references" not in first
    sent = second["input_references"][0]["image_url"]["url"]
    assert base64.b64decode(sent.split(",")[1]) == PNG
    service["paid"] = httpx.Response(402)
    last = await ask(client, chat, text="Another", make="image")
    assert "no credit" in last["error"]


@pytest.mark.parametrize(
    "answer, words",
    [
        (httpx.Response(429), "busy"),
        (httpx.Response(500), "not working"),
        (httpx.Response(200, content=b"<html>"), "broken"),
    ],
)
async def test_failures_are_explained(client, service, answer, words):
    service["free"] = answer
    last = await ask(client, await new_chat(client), text="A kite", make="image")
    assert words in last["error"] and not last["cards"]


async def test_limit_and_switching_off(client, llm, service, settings, monkeypatch):
    monkeypatch.setattr(images, "PER_HOUR", 1)
    chat = await new_chat(client)
    await ask(client, chat, text="A kite", make="image")
    last = await ask(client, chat, text="A kite", make="image")
    assert "an hour" in last["error"]
    settings.anu_image_model = "off"
    body = {"text": "A kite", "make": "image"}
    reply = await client.post(f"/api/chats/{chat}/run", json=body)
    assert reply.status_code == 400
    await ask(client, chat, text="Hi")
    assert "create_image" not in llm.tools[-1]


async def test_branch_share_and_export(client, service):
    chat = await new_chat(client)
    last = await ask(client, chat, text="A kite", make="image")
    url = f"/api/chats/{chat}/branch"
    branch = (await client.post(url, json={"message_id": last["id"]})).json()["id"]
    share = (await client.post(f"/api/chats/{chat}/share")).json()["share_id"]
    shared = (await client.get(f"/api/shared/{share}")).json()["messages"]
    assert "not shared" in shared[-1]["content"]
    assert "[Image: A kite.png]" in (await client.get(f"/api/chats/{chat}/export")).text
    await client.delete(f"/api/chats/{chat}")
    copy = (await messages(client, branch))[-1]["cards"][0]["file"]
    assert copy != last["cards"][0]["file"]
    assert (await client.get(f"/api/files/{copy}")).content == PNG


async def test_questions_come_before_drawing_when_the_model_asks(client, llm):
    llm.script = ["What should you be wearing?"]
    chat = await new_chat(client)
    await say(client, chat, "draw me, but ask me first", make="image")
    last = (await messages(client, chat))[-1]
    assert last["content"] == "What should you be wearing?"
    assert not last["cards"] and not last["error"]
