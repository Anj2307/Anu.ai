"""The owner's page: only theirs, and never anyone's words or keys."""

import logging

from anu.core import logbook
from tests.conftest import new_chat, new_client, say, signed_in


async def test_only_the_first_account_or_a_listed_one_sees_it(app, client, settings):
    assert (await client.get("/api/me")).json()["admin"] is True
    assert (await client.get("/api/admin/overview")).status_code == 200
    async with signed_in(app, "second@example.com") as second:
        assert (await second.get("/api/me")).json()["admin"] is False
        assert (await second.get("/api/admin/overview")).status_code == 404
        settings.anu_admin_emails = "Second@example.com"
        assert (await second.get("/api/admin/overview")).status_code == 200
        assert (await client.get("/api/admin/overview")).status_code == 404
    async with new_client(app) as anyone:
        assert (await anyone.get("/api/admin/overview")).status_code == 401
        assert "Anu admin" in (await anyone.get("/admin")).text


async def test_it_counts_without_showing_what_was_said(client):
    await say(client, await new_chat(client), "my secret plan is purple")
    logbook.install()
    logging.getLogger("anu.test").warning(
        "Failed for bob@example.com with sk-abcdefghijklmnopqrstu"
    )
    reply = await client.get("/api/admin/overview")
    got = reply.json()
    assert got["totals"]["users"] == 1 and got["totals"]["messages"] == 2
    assert got["users"][0]["messages"] == 1 and len(got["days"]) == 14
    assert "purple" not in reply.text
    assert "bob@example.com" not in reply.text and "abcdefghij" not in reply.text
    assert any("[email]" in w["text"] for w in got["warnings"])
