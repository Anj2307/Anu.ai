"""Daily allowances, and suspending people."""

import pytest
from sqlalchemy import select

from anu.core.db import Task, Usage, User, now
from anu.services import plans
from anu.services.worker import Worker
from tests.conftest import new_chat, new_client, say


@pytest.fixture
def settings(settings):
    return settings.model_copy(update={"anu_plans": "Free:1000, Pro:0"})


async def spend(app, email, tokens, model="openrouter/free", at=None):
    async with app.state.services.db.write() as s:
        owner = await s.scalar(select(User.id).where(User.email == email))
        s.add(
            Usage(
                user_id=owner,
                model=model,
                purpose="reply",
                input_tokens=tokens,
                output_tokens=0,
                cached_tokens=0,
                created_at=at or now(),
            )
        )
    return owner


async def test_a_plan_runs_out_and_a_better_one_helps(app, client, other):
    chat = await new_chat(other)
    owner = await spend(app, "b@example.com", 600)
    await spend(app, "b@example.com", 9000, model="openai:gpt-9")  # their own key
    await spend(app, "b@example.com", 9000, at=now() - 2 * 86400)
    shown = (await other.get("/api/usage")).json()["plan"]
    assert shown == {"name": "Free", "limit": 1000, "used": 600}
    await say(other, chat, "still fine")

    await spend(app, "b@example.com", 400)
    reply = await other.post(f"/api/chats/{chat}/run", json={"text": "more"})
    assert reply.status_code == 429 and "Free plan" in reply.json()["detail"]

    path = f"/api/admin/users/{owner}"
    assert (await other.patch(path, json={"plan": "Pro"})).status_code == 404
    assert (await client.patch(path, json={"plan": "Gold"})).status_code == 400
    assert (await client.patch(path, json={"plan": "Pro"})).status_code == 200
    await say(other, chat, "and on")
    people = (await client.get("/api/admin/overview")).json()["users"]
    [person] = [p for p in people if p["email"] == "b@example.com"]
    assert person["plan"] == "Pro" and person["today"] == 1000


async def test_suspending_signs_out_and_keeps_out(app, client, other):
    chat = await new_chat(other)
    owner = await spend(app, "b@example.com", 0)
    path = f"/api/admin/users/{owner}"
    mine = (await client.get("/api/admin/overview")).json()["users"][0]
    myself = f"/api/admin/users/{mine['id']}"
    assert (await client.patch(myself, json={"suspended": True})).status_code == 400
    assert (await client.patch(path, json={"suspended": True})).status_code == 200
    assert (await other.get("/api/me")).status_code == 401
    login = {"email": "b@example.com", "password": "correct horse"}
    async with new_client(app) as fresh:
        reply = await fresh.post("/api/login", json=login)
        assert reply.status_code == 403 and "suspended" in reply.json()["detail"]
    services = app.state.services
    async with services.db.write() as s:  # what they track stops as well
        s.add(Task(user_id=owner, conversation_id=chat, prompt="x", next_run=now() - 1))
    await Worker(services).tick()
    async with services.db.read() as s:
        assert await s.scalar(select(Task.status)) == "paused"
    assert (await client.patch(path, json={"suspended": False})).status_code == 200
    assert (await other.post("/api/login", json=login)).status_code == 200


async def test_tracking_waits_when_the_tokens_are_used_up(app, client):
    chat = await new_chat(client)
    owner = await spend(app, "a@example.com", 1000)
    services = app.state.services
    async with services.db.write() as s:
        s.add(Task(user_id=owner, conversation_id=chat, prompt="x", next_run=now() - 1))
    await Worker(services).tick()
    async with services.db.read() as s:
        task = await s.scalar(select(Task))
    assert task.status == "active" and task.lease_until > now() + 3000


def test_reading_the_list(settings):
    assert [p.tokens for p in plans.plans(settings)] == [1000, 0]
    assert plans.plans(settings.model_copy(update={"anu_plans": ""})) == []
    with pytest.raises(ValueError, match="Free:50000"):
        plans.plans(settings.model_copy(update={"anu_plans": "Free"}))
