from sqlalchemy import select

from anu.core.db import Session, User
from tests.conftest import new_chat, new_client, say, signed_in
from tests.test_files import PNG, upload


async def test_everything_needs_a_login(app):
    async with new_client(app) as anon:
        for path in ("me", "chats", "chats/x", "files", "files/x", "memories"):
            assert (await anon.get(f"/api/{path}")).status_code == 401, path


async def test_users_cannot_reach_each_other(client, other):
    chat = await new_chat(client)
    await say(client, chat, "secret")
    message = (await client.get(f"/api/chats/{chat}")).json()["messages"][0]["id"]
    file = (await upload(client, "a.png", PNG, chat)).json()["id"]
    await client.post("/api/memories", json={"text": "mine"})
    memory = (await client.get("/api/memories")).json()[0]["id"]

    tries = [
        ("GET", f"chats/{chat}", None),
        ("PATCH", f"chats/{chat}", {"title": "x"}),
        ("DELETE", f"chats/{chat}", None),
        ("GET", f"chats/{chat}/export", None),
        ("POST", f"chats/{chat}/share", None),
        ("DELETE", f"chats/{chat}/share", None),
        ("POST", f"chats/{chat}/run", {"text": "x"}),
        ("POST", f"messages/{message}/feedback", {"value": 1}),
        ("GET", f"files/{file}", None),
        ("DELETE", f"files/{file}", None),
        ("POST", f"memories/{memory}/keep", None),
        ("DELETE", f"memories/{memory}", None),
    ]
    for method, path, body in tries:
        reply = await other.request(method, f"/api/{path}", json=body)
        assert reply.status_code == 404, (method, path)
    assert (await upload(other, "b.png", PNG, chat)).status_code == 404
    # Attaching someone else's file to your own chat attaches nothing.
    own = await new_chat(other)
    reply = await other.post(f"/api/chats/{own}/run", json={"files": [file]})
    assert reply.status_code == 400
    assert (await other.get("/api/chats", params={"q": "secret"})).json()["chats"] == []


async def test_cross_site_writes_are_refused(client):
    reply = await client.post("/api/chats", headers={"Origin": "https://evil.example"})
    assert reply.status_code == 403
    reply = await client.post("/api/chats", headers={"Origin": "http://test"})
    assert reply.status_code == 200


async def test_oversized_body_is_refused(client, settings):
    big = b"x" * (settings.max_upload_mb * 1024**2 + 200_000)
    assert (await upload(client, "a.txt", big)).status_code == 413


async def test_passwords_and_tokens_are_not_stored(app, client):
    async with app.state.services.db.read() as s:
        user = await s.scalar(select(User))
        session = await s.scalar(select(Session))
    assert "correct horse" not in user.password_hash
    assert session.token_hash != client.cookies["anu_session"]


async def test_login_logout_and_throttling(app, client):
    async with new_client(app) as c:
        good = {"email": "A@example.com", "password": "correct horse"}
        assert (await c.post("/api/login", json=good)).status_code == 200
        token = c.cookies["anu_session"]
        await c.post("/api/logout")
        c.cookies.set("anu_session", token)
        assert (await c.get("/api/me")).status_code == 401
        bad = {**good, "password": "nope"}
        codes = [(await c.post("/api/login", json=bad)).status_code for _ in range(12)]
        assert codes[0] == 401 and codes[-1] == 429


async def test_password_change_signs_out_other_devices(app, client):
    async with new_client(app) as second:
        good = {"email": "a@example.com", "password": "correct horse"}
        await second.post("/api/login", json=good)
        body = {"current": "correct horse", "new": "battery staple"}
        assert (await client.post("/api/me/password", json=body)).status_code == 200
        assert (await second.get("/api/me")).status_code == 401
        assert (await client.get("/api/me")).status_code == 200


async def test_account_deletion_removes_everything(app):
    async with signed_in(app, "gone@example.com") as c:
        chat = await new_chat(c)
        await say(c, chat)
        wrong = await c.post("/api/me/delete", json={"password": "wrong"})
        assert wrong.status_code == 403
        await c.post("/api/me/delete", json={"password": "correct horse"})
        assert (await c.get("/api/me")).status_code == 401
    async with app.state.services.db.read() as s:
        assert await s.scalar(select(User)) is None


async def test_security_headers(client):
    reply = await client.get("/")
    assert "script-src 'self'" in reply.headers["content-security-policy"]
    assert reply.headers["x-content-type-options"] == "nosniff"


async def test_common_passwords_are_refused(app):
    async with new_client(app) as client:
        for password in ("password123", "Password123", "asha.rao@example.com"):
            body = {"email": "asha.rao@example.com", "password": password}
            assert (await client.post("/api/signup", json=body)).status_code == 400


async def test_sign_ins_are_listed_and_others_can_be_signed_out(app, client):
    async with new_client(app) as second:
        body = {"email": "a@example.com", "password": "wrong password"}
        assert (await second.post("/api/login", json=body)).status_code == 401
        body["password"] = "correct horse"
        assert (await second.post("/api/login", json=body)).status_code == 200
        seen = (await client.get("/api/me/security")).json()
        assert seen["devices"] == 2
        assert [e["action"] for e in seen["events"]] == ["signed_in", "sign_in_failed"]
        assert (await client.post("/api/me/sign-out-others")).status_code == 200
        assert (await second.get("/api/me")).status_code == 401
        assert (await client.get("/api/me")).status_code == 200
    headers = (await client.get("/")).headers
    assert headers["cross-origin-opener-policy"] == "same-origin"


async def test_the_product_page_is_open_to_everyone(app):
    async with new_client(app) as anyone:
        page = await anyone.get("/welcome")
        assert page.status_code == 200 and "Where your data goes" in page.text
        manifest = (await anyone.get("/static/manifest.json")).json()
        for address in (manifest["start_url"], *(i["src"] for i in manifest["icons"])):
            assert (await anyone.get(address)).status_code == 200
        assert "manifest-src 'self'" in page.headers["content-security-policy"]
