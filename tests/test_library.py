import sqlite3

from sqlalchemy import select

from anu.core.db import Conversation, Database, File
from tests.conftest import messages, new_chat, say
from tests.test_files import PNG, upload


async def new_project(client, **body):
    reply = await client.post("/api/projects", json={"name": "Trip", **body})
    assert reply.status_code == 200, reply.text
    return reply.json()["id"]


async def project_chat(client, project):
    reply = await client.post("/api/chats", json={"project_id": project})
    return reply.json()["id"]


async def add_file(client, project, data):
    form = {"files": {"file": ("notes.txt", data)}, "data": {"project_id": project}}
    return await client.post("/api/files", **form)


async def test_project_shares_files_and_instructions_only_inside(client, llm):
    project = await new_project(client, instructions="Answer like a pirate")
    await add_file(client, project, b"The hotel code is mango42")
    await say(client, await project_chat(client, project), "What is the hotel code?")
    prompt = llm.seen[-1][0].content
    assert "mango42" in prompt and "like a pirate" in prompt
    await say(client, await new_chat(client), "What is the hotel code?")
    prompt = llm.seen[-1][0].content
    assert "mango42" not in prompt and "pirate" not in prompt
    assert (await client.get("/api/files")).json() == []


async def test_project_chats_are_listed_in_the_project(client):
    project = await new_project(client)
    chat = await project_chat(client, project)
    await say(client, chat, "Plan Goa")

    async def ids(**params):
        reply = await client.get("/api/chats", params=params)
        return [c["id"] for c in reply.json()["chats"]]

    assert await ids() == []
    assert await ids(project=project) == [chat]
    assert await ids(q="goa") == [chat]
    await client.patch(f"/api/chats/{chat}", json={"project_id": ""})
    assert await ids() == [chat] and await ids(project=project) == []


async def test_deleting_a_project_keeps_its_chats(app, client):
    project = await new_project(client)
    file = (await add_file(client, project, b"text here")).json()["id"]
    chat = await project_chat(client, project)
    await say(client, chat)
    await client.delete(f"/api/projects/{project}")
    listed = (await client.get("/api/chats")).json()["chats"]
    assert [c["id"] for c in listed] == [chat]
    assert not app.state.services.files.path(file).exists()


async def test_library_lists_and_reuses_files(client):
    chat = await new_chat(client)
    file = (await upload(client, "cat.png", PNG, chat)).json()["id"]
    await upload(client, "notes.txt", b"some text")
    found = (await client.get("/api/library")).json()
    assert {f["name"] for f in found["files"]} == {"cat.png", "notes.txt"}
    assert found["used"] == len(PNG) + 9
    images = (await client.get("/api/library", params={"kind": "image"})).json()
    assert [f["name"] for f in images["files"]] == ["cat.png"]
    target = await new_chat(client)
    copy = await client.post(f"/api/files/{file}/copy", json={"chat_id": target})
    await client.delete(f"/api/chats/{chat}")
    assert (await client.get(f"/api/files/{copy.json()['id']}")).content == PNG


async def test_prompts(client):
    await client.post("/api/prompts", json={"text": "Summarise this in 3 points"})
    saved = (await client.get("/api/prompts")).json()
    assert saved[0]["title"] == "Summarise this in 3 points"
    await client.delete(f"/api/prompts/{saved[0]['id']}")
    assert (await client.get("/api/prompts")).json() == []


async def test_branch_is_independent(app, client):
    chat = await new_chat(client)
    file = (await upload(client, "a.txt", b"the code is 77", chat)).json()["id"]
    await say(client, chat, "First", files=[file])
    await say(client, chat, "Second")
    reply = (await messages(client, chat))[1]
    branch = await client.post(
        f"/api/chats/{chat}/branch", json={"message_id": reply["id"]}
    )
    branch = branch.json()["id"]
    await client.delete(f"/api/chats/{chat}")
    copied = await messages(client, branch)
    assert [m["content"] for m in copied] == ["First", "Hello from Anu"]
    assert (await client.get(f"/api/files/{copied[0]['files'][0]['id']}")).is_success
    await say(client, branch, "Other way")
    assert len(await messages(client, branch)) == 4


async def test_other_users_are_kept_out(client, other):
    project = await new_project(client)
    chat = await new_chat(client)
    await say(client, chat)
    message = (await messages(client, chat))[0]["id"]
    file = (await upload(client, "a.png", PNG, chat)).json()["id"]
    await client.post("/api/prompts", json={"text": "mine"})
    prompt = (await client.get("/api/prompts")).json()[0]["id"]
    theirs = await new_chat(other)
    tries = [
        ("GET", f"projects/{project}", None),
        ("PUT", f"projects/{project}", {"name": "x"}),
        ("DELETE", f"projects/{project}", None),
        ("POST", "chats", {"project_id": project}),
        ("PATCH", f"chats/{theirs}", {"project_id": project}),
        ("POST", f"chats/{chat}/branch", {"message_id": message}),
        ("POST", f"chats/{theirs}/branch", {"message_id": message}),
        ("POST", f"files/{file}/copy", {"chat_id": chat}),
        ("DELETE", f"prompts/{prompt}", None),
    ]
    for method, path, body in tries:
        reply = await other.request(method, f"/api/{path}", json=body)
        assert reply.status_code == 404, (method, path)
    copy = await other.post(f"/api/files/{file}/copy", json={"chat_id": theirs})
    assert copy.status_code == 400
    assert (await add_file(other, project, b"text")).status_code == 404
    assert (await other.get("/api/library")).json()["files"] == []
    assert (await other.get("/api/chats", params={"project": project})).json()[
        "chats"
    ] == []


async def test_older_database_is_upgraded_in_place(tmp_path):
    path = tmp_path / "old.db"
    url = f"sqlite+aiosqlite:///{path.as_posix()}"
    db = Database(url)
    await db.create_tables()
    await db.close()
    old = sqlite3.connect(path)
    for table in ("conversations", "files"):
        old.execute(f"DROP INDEX ix_{table}_project_id")
        old.execute(f"ALTER TABLE {table} DROP COLUMN project_id")
    old.execute("ALTER TABLE users DROP COLUMN style")
    old.execute("ALTER TABLE users DROP COLUMN auto_memory")
    for column in ("shield", "plan", "suspended", "totp", "totp_used", "recovery"):
        old.execute(f"ALTER TABLE users DROP COLUMN {column}")
    old.execute("DROP INDEX ix_users_google_sub")
    old.execute("ALTER TABLE users DROP COLUMN google_sub")
    old.execute("INSERT INTO users VALUES ('u','e','p','','','','',0,0,0,0)")
    old.commit()
    old.close()
    db = Database(url)
    await db.create_tables()
    await db.create_tables()  # a second start changes nothing
    async with db.write() as s:
        s.add(Conversation(user_id="u", project_id="p"))
    async with db.read() as s:
        assert await s.scalar(select(Conversation.project_id)) == "p"
        assert await s.scalar(select(File.project_id)) is None
    await db.close()
