"""Two-step sign-in, and taking one's data away."""

import io
import json
import time
import zipfile

from sqlalchemy import select

from anu.core import totp
from anu.core.db import User
from anu.services import signin
from tests.conftest import new_chat, new_client, say
from tests.test_files import PNG, upload

LOGIN = {"email": "a@example.com", "password": "correct horse"}


def test_codes_follow_the_standard():
    # From RFC 6238, appendix B: the last six digits for SHA-1.
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    known = {59: "287082", 1111111109: "081804", 20000000000: "353130"}
    for at, code in known.items():
        assert totp.code_at(secret, at // 30) == code


async def switch_on(client):
    password = {"password": LOGIN["password"]}
    begun = (await client.post("/api/me/two-step/start", json=password)).json()
    assert begun["qr"].startswith("<?xml") or begun["qr"].startswith("<svg")
    counter = int(time.time() // 30)
    body = {"token": begun["token"], "code": totp.code_at(begun["secret"], counter)}
    reply = await client.post("/api/me/two-step", json=body)
    return begun["secret"], reply.json()["codes"], body


async def test_a_password_alone_is_no_longer_enough(app, client, other):
    wrong = {"password": "nope"}
    reply = await client.post("/api/me/two-step/start", json=wrong)
    assert reply.status_code == 403
    secret, codes, body = await switch_on(client)
    assert len(set(codes)) == 8
    # Someone else's set-up cannot be used.
    assert (await other.post("/api/me/two-step", json=body)).status_code == 400
    me = (await client.get("/api/me")).json()
    assert me["two_step"] and me["recovery_left"] == 8
    async with app.state.services.db.read() as s:
        user = await s.scalar(select(User).where(User.email == LOGIN["email"]))
    assert secret not in user.totp and codes[0] not in json.dumps(user.recovery)

    async with new_client(app) as fresh:
        reply = await fresh.post("/api/login", json=LOGIN)
        assert reply.json() == {"ok": False, "second_step": True}
        assert (await fresh.get("/api/me")).status_code == 401
        for code, status in (
            ("000000", 401),
            (body["code"], 401),  # already used while switching on
            (codes[0].upper(), 200),
            (codes[0], 401),  # works once
            (totp.code_at(secret, int(time.time() // 30) + 1), 200),
        ):
            reply = await fresh.post("/api/login", json={**LOGIN, "code": code})
            assert reply.status_code == status, code
        assert (await fresh.get("/api/me")).json()["recovery_left"] == 7

    password = {"password": LOGIN["password"]}
    await client.post("/api/me/two-step/off", json=password)
    async with new_client(app) as fresh:
        assert (await fresh.post("/api/login", json=LOGIN)).json() == {"ok": True}


async def test_a_reset_link_does_not_skip_the_second_step(
    app, client, settings, monkeypatch
):
    links = []

    async def keep(settings, to, link):
        links.append(link.split("#reset=")[1])

    monkeypatch.setattr(signin, "send_reset", keep)
    settings.smtp_host = "smtp.test"
    await switch_on(client)
    async with new_client(app) as thief:
        await thief.post("/api/password/forgot", json={"email": LOGIN["email"]})
        new = {"token": links[0], "new": "green teapot 7"}
        reply = await thief.post("/api/password/reset", json=new)
        assert reply.json() == {"ok": True, "sign_in": True}
        assert (await thief.get("/api/me")).status_code == 401


async def test_taking_the_data_away(client, other, llm):
    chat = await new_chat(client)
    await upload(client, "../my photo.png", PNG, chat)
    llm.script = ["Blue suits you"]
    await say(client, chat, "Which colour?")
    await client.post("/api/memories", json={"text": "Likes blue"})
    await other.post("/api/memories", json={"text": "Someone else's secret"})
    reply = await client.get("/api/me/data")
    assert reply.headers["content-type"] == "application/zip"
    box = zipfile.ZipFile(io.BytesIO(reply.content))
    names = box.namelist()
    assert not any(".." in n.split("/") for n in names)
    [photo] = [n for n in names if n.startswith("files/")]
    assert box.read(photo) == PNG
    [text] = [n for n in names if n.startswith("chats/")]
    assert "Blue suits you" in box.read(text).decode()
    raw = box.read("data.json").decode()
    data = json.loads(raw)
    assert data["memories"][0]["text"] == "Likes blue"
    assert data["chats"][0]["messages"][0]["content"] == "Which colour?"
    for private in ("Someone else", "password_hash", "token_hash", '"secret"'):
        assert private not in raw
