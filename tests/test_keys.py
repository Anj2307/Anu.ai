"""The user's own model keys, with OpenRouter behind them."""

import sqlite3

import pytest

from anu.agent import llm as llm_module
from anu.agent.llm import LLM, LLMError
from anu.services import providers
from tests.conftest import new_chat, say, signed_in

KEY = "sk-test-abcdefghijklmnop1234"


@pytest.fixture
def listed(monkeypatch):
    async def fetch(name, key):
        if "wrong" in key:
            raise providers.ProviderError("OpenAI refused that key.")
        return ["gpt-9-mini", "gpt-9"]

    monkeypatch.setattr(providers, "fetch_models", fetch)


async def save(client, key=KEY, name="openai"):
    return await client.put(f"/api/keys/{name}", json={"key": key})


async def test_a_key_is_stored_encrypted_and_never_returned(
    app, client, listed, settings
):
    assert (await save(client)).json() == {"model": "openai:gpt-9-mini"}
    [row] = [p for p in (await client.get("/api/keys")).json() if p["hint"]]
    assert row["hint"] == "1234" and row["models"] == ["gpt-9-mini", "gpt-9"]
    everything = [await client.get(u) for u in ("/api/keys", "/api/me")]
    assert all(KEY not in r.text for r in everything)
    me = everything[1].json()
    assert me["own_models"] == [
        {"id": "openai:gpt-9-mini", "label": "OpenAI: gpt-9-mini"}
    ]
    path = settings.database_url.split("///")[1]
    [[secret]] = sqlite3.connect(path).execute("select secret from api_keys")
    assert KEY not in secret
    async with signed_in(app, "other@example.com") as other:
        assert not any(p["hint"] for p in (await other.get("/api/keys")).json())


async def test_the_model_can_be_changed_and_the_key_removed(client, listed):
    await save(client)
    pick = {"model": "gpt-9"}
    assert (await client.patch("/api/keys/openai", json=pick)).status_code == 200
    odd = {"model": "not-mine"}
    assert (await client.patch("/api/keys/openai", json=odd)).status_code == 404
    await client.delete("/api/keys/openai")
    assert (await client.get("/api/me")).json()["own_models"] == []


async def test_bad_keys_are_refused(client, listed):
    assert (await save(client, "sk-wrong-key-000000")).status_code == 400
    assert (await save(client, "short")).status_code == 422
    assert (await save(client, name="nobody")).status_code == 422


async def test_the_run_gets_its_owners_key(client, llm, listed):
    await save(client)
    seen = []
    real = llm.stream

    async def stream(*args, **kwargs):
        seen.append((providers.KEYS.get(), providers.CHOSEN.get()))
        async for chunk in real(*args, **kwargs):
            yield chunk

    llm.stream = stream
    await say(client, await new_chat(client), "Hi", model="openai:gpt-9")
    assert seen[0] == ({"openai": KEY}, "openai:gpt-9")


class Answer:
    """Stands in for one provider's chat model."""

    def __init__(self, name, reply):
        self.name, self.reply = name, reply

    async def astream(self, messages):
        if isinstance(self.reply, Exception):
            raise self.reply
        from langchain_core.messages import AIMessageChunk

        yield AIMessageChunk(content=self.reply)


class Refused(Exception):
    status_code = 401


async def ask(settings, own, spare, monkeypatch, app_key="router-key"):
    settings.openrouter_api_key = app_key
    model = LLM(settings)
    monkeypatch.setattr(model, "_own_client", lambda p, m: Answer(p, own))
    monkeypatch.setattr(model, "_client", lambda name, quick: Answer(name, spare))
    told = []
    providers.KEYS.set({"openai": KEY})
    providers.NOTICE.set(told.append)
    try:
        chunks = model.stream([], model="openai:gpt-9")
        return "".join([c.content async for c in chunks]), told
    finally:
        providers.KEYS.set({})
        providers.NOTICE.set(None)


async def test_the_users_model_answers_first(settings, monkeypatch):
    assert await ask(settings, "mine", "spare", monkeypatch) == ("mine", [])


async def test_openrouter_steps_in_and_says_so(settings, monkeypatch):
    text, [told] = await ask(settings, Refused(), "spare", monkeypatch)
    assert text == "spare"
    assert "refused your key" in told and "OpenRouter model answered" in told


async def test_without_a_spare_the_users_problem_is_explained(settings, monkeypatch):
    monkeypatch.setattr(llm_module, "RECONNECT", ())
    with pytest.raises(LLMError, match="OpenAI refused your key"):
        await ask(settings, Refused(), "spare", monkeypatch, app_key="")
    with pytest.raises(LLMError, match="OpenAI refused your key"):
        await ask(settings, Refused(), RuntimeError("busy"), monkeypatch)


def test_a_used_up_free_allowance_is_not_called_busy():
    error = Refused("Rate limit exceeded: free-models-per-day. Add 10 credits")
    error.status_code = 429
    assert "used up" in LLM._explain(error)
    error = Refused("Too many requests")
    error.status_code = 429
    assert "busy" in LLM._explain(error)
