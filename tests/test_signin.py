"""Google sign-in, forgotten passwords and the label saying where a reply came from."""

import base64
import json
import time
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select, update

from anu.core.db import Session, User
from anu.services import signin
from tests.conftest import new_chat, new_client, say

PASSWORD = "blue kettle 42"


@pytest.fixture
def settings(settings):
    return settings.model_copy(
        update={
            "anu_public_url": "http://test",
            "smtp_host": "smtp.test",  # the send itself is replaced below
            "google_client_id": "client-1",
            "google_client_secret": "not-a-real-secret",
        }
    )


@pytest.fixture
def links(monkeypatch):
    sent = []

    async def keep(settings, to, link):
        sent.append((to, link.split("#reset=")[1]))

    monkeypatch.setattr(signin, "send_reset", keep)
    return sent


def google_says(monkeypatch, email, sub="g-1"):
    async def account(settings, code, verifier):
        return {"sub": sub, "email": email, "name": "Google Name"}

    monkeypatch.setattr(signin, "google_account", account)


async def with_google(client, connect=False):
    start = await client.get("/api/auth/google", params={"connect": connect})
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
    return await client.get(
        "/api/auth/google/callback", params={"code": "c", "state": state}
    )


async def sign_up(client, email):
    body = {"email": email, "password": PASSWORD}
    assert (await client.post("/api/signup", json=body)).status_code == 200


async def test_reset_link_works_once_and_signs_others_out(app, links):
    async with new_client(app) as old, new_client(app) as fresh:
        await sign_up(old, "a@example.com")
        ask = {"email": " A@Example.com"}
        assert (await fresh.post("/api/password/forgot", json=ask)).json() == {
            "ok": True
        }
        to, token = links[0]
        assert to == "a@example.com"

        weak = {"token": token, "new": "password123"}
        assert (await fresh.post("/api/password/reset", json=weak)).status_code == 400
        good = {"token": token, "new": "green teapot 7"}
        assert (await fresh.post("/api/password/reset", json=good)).status_code == 200
        assert (await fresh.get("/api/me")).status_code == 200
        assert (await old.get("/api/me")).status_code == 401
        assert (await fresh.post("/api/password/reset", json=good)).status_code == 400

        login = {"email": "a@example.com", "password": PASSWORD}
        assert (await old.post("/api/login", json=login)).status_code == 401
        login["password"] = "green teapot 7"
        assert (await old.post("/api/login", json=login)).status_code == 200


async def test_forgot_does_not_say_who_has_an_account(app, links):
    async with new_client(app) as anon:
        ask = {"email": "nobody@example.com"}
        assert (await anon.post("/api/password/forgot", json=ask)).json() == {
            "ok": True
        }
        assert not links
        for _ in range(2):
            await anon.post("/api/password/forgot", json=ask)
        assert (await anon.post("/api/password/forgot", json=ask)).status_code == 429


async def test_no_reset_without_mail_on_a_real_server(settings):
    real = settings.model_copy(
        update={"anu_public_url": "https://anu.example", "smtp_host": ""}
    )
    assert signin.reset_way(real) == ""
    assert signin.reset_way(settings.model_copy(update={"smtp_host": "s"})) == "mail"


async def test_google_makes_an_account_without_a_password(app, monkeypatch):
    google_says(monkeypatch, "new@example.com")
    async with new_client(app) as client:
        reply = await with_google(client)
        assert reply.headers["location"] == "/#"
        me = (await client.get("/api/me")).json()
        assert me["email"] == "new@example.com"
        assert me["google"] and not me["has_password"]
        empty = {"email": "new@example.com", "password": ""}
        assert (await client.post("/api/login", json=empty)).status_code == 401
        # Having just signed in is proof enough; an old session is not.
        services = app.state.services
        async with services.db.write() as s:
            await s.execute(
                update(Session).values(expires_at=Session.expires_at - 3600)
            )
        assert (await client.post("/api/me/delete", json={})).status_code == 403
        await with_google(client)
        assert (await client.post("/api/me/delete", json={})).status_code == 200


async def test_google_does_not_take_over_an_account(app, monkeypatch):
    google_says(monkeypatch, "a@example.com")
    async with new_client(app) as owner, new_client(app) as other:
        await sign_up(owner, "a@example.com")
        reply = await with_google(other)
        assert reply.headers["location"] == "/#signin=exists"
        assert (await other.get("/api/me")).status_code == 401
        reply = await with_google(owner, connect=True)
        assert reply.headers["location"] == "/#google=connected"
        assert (await with_google(other)).headers["location"] == "/#"
        assert (await other.get("/api/me")).json()["email"] == "a@example.com"


async def test_only_the_same_address_can_be_connected(app, monkeypatch):
    google_says(monkeypatch, "someone-else@example.com")
    async with new_client(app) as client:
        await sign_up(client, "a@example.com")
        reply = await with_google(client, connect=True)
        assert reply.headers["location"] == "/#google=mismatch"
        async with app.state.services.db.read() as s:
            assert (await s.scalar(select(User))).google_sub is None


async def test_connecting_needs_the_address_google_returns_to(client):
    away = {"Host": "127.0.0.1"}
    reply = await client.get("/api/auth/google?connect=true", headers=away)
    assert reply.headers["location"] == "/#google=address"
    reply = await client.get("/api/auth/google", headers=away)
    assert reply.headers["location"] == "http://test/api/auth/google"


async def test_google_answer_must_match_the_question(app, monkeypatch):
    google_says(monkeypatch, "a@example.com")
    async with new_client(app) as client:
        await client.get("/api/auth/google")
        reply = await client.get(
            "/api/auth/google/callback", params={"code": "c", "state": "made up"}
        )
        assert reply.headers["location"] == "/#signin=failed"
        assert (await client.get("/api/me")).status_code == 401


def test_only_a_confirmed_google_identity_is_believed():
    good = {
        "iss": "https://accounts.google.com",
        "aud": "client-1",
        "exp": time.time() + 60,
        "email": "a@example.com",
        "email_verified": True,
        "sub": "1",
    }

    def token(claims):
        return f"h.{base64.urlsafe_b64encode(json.dumps(claims).encode()).decode()}.s"

    assert signin.claims(token(good), "client-1")["sub"] == "1"
    for wrong in (
        {"iss": "https://evil.example"},
        {"aud": "another-app"},
        {"exp": time.time() - 1},
        {"email_verified": False},
    ):
        with pytest.raises(ValueError):
            signin.claims(token({**good, **wrong}), "client-1")


async def test_replies_say_where_they_came_from(client, llm):
    chat = await new_chat(client)
    await say(client, chat, "hi")
    llm.script = [[("calculator", {"expression": "2+2"})], "Four"]
    await say(client, chat, "2+2?")
    messages = (await client.get(f"/api/chats/{chat}")).json()["messages"]
    assert [m.get("sources") for m in messages if m["role"] == "assistant"] == [
        [],
        ["Calculator"],
    ]
