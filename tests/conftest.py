import asyncio
import json
from contextlib import asynccontextmanager

import httpx
import pytest
from langchain_core.messages import AIMessageChunk

from anu.app import create_app
from anu.config import Settings


class FakeLLM:
    """Replays scripted replies: a string, or a list of (tool name, args)."""

    def __init__(self):
        self.script = []
        self.seen = []
        self.tools = []
        self.thoughts = []  # reasoning sent before each reply
        self.delay = 0
        self.default = "Hello from Anu"

    async def stream(self, messages, tools=None, model=None, vision=False):
        self.seen.append(messages)
        self.tools.append([t["function"]["name"] for t in tools or []])
        self.vision = vision
        step = self.script.pop(0) if self.script else self.default
        if isinstance(step, Exception):
            raise step
        name = f"reply{len(self.seen)}"  # real replies have one id throughout
        for thought in self.thoughts.pop(0) if self.thoughts else []:
            kept = {"reasoning_content": thought}
            yield AIMessageChunk("", id=name, additional_kwargs=kept)
        if isinstance(step, str):
            for word in step.split(" "):
                await asyncio.sleep(self.delay)
                yield AIMessageChunk(content=word + " ")
        else:
            yield AIMessageChunk(
                content="",
                tool_call_chunks=[
                    {
                        "name": name,
                        "args": json.dumps(args),
                        "id": f"call{len(self.seen)}_{i}",
                        "index": i,
                    }
                    for i, (name, args) in enumerate(step)
                ],
            )

    async def complete(self, messages):
        return "A short title"


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None,
        openrouter_api_key="test",
        tavily_api_key="",
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}",
        data_dir=tmp_path,
        serpapi_api_key="",
        duffel_api_key="",
        langsmith_api_key="",
        anu_ocr_language="",
        redis_url="",
        anu_worker=False,
        runs_per_minute=1000,
        requests_per_minute=10_000,
    )


@pytest.fixture
def llm():
    return FakeLLM()


@pytest.fixture
async def app(settings, llm):
    app = create_app(settings, llm)
    async with app.router.lifespan_context(app):
        yield app


def new_client(app):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )


@asynccontextmanager
async def signed_in(app, email):
    body = {"email": email, "password": "correct horse", "name": "A"}
    async with new_client(app) as client:
        reply = await client.post("/api/signup", json=body)
        assert reply.status_code == 200, reply.text
        yield client


@pytest.fixture
async def client(app):
    async with signed_in(app, "a@example.com") as client:
        yield client


@pytest.fixture
async def other(app):
    async with signed_in(app, "b@example.com") as client:
        yield client


async def new_chat(client):
    return (await client.post("/api/chats")).json()["id"]


async def say(client, chat, text="Hi", **body):
    """Send a message and return every streamed event."""
    reply = await client.post(f"/api/chats/{chat}/run", json={"text": text, **body})
    assert reply.status_code == 200, reply.text
    return [
        json.loads(line[6:])
        for line in reply.text.splitlines()
        if line.startswith("data: ")
    ]


async def messages(client, chat):
    return (await client.get(f"/api/chats/{chat}")).json()["messages"]
