"""Checks what really leaves for LangSmith, using a local stand-in server."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from anu.app import create_app
from anu.core.tracing import mask
from tests.conftest import new_chat, say, signed_in

SECRETS = ("model-key", "trace-key", "prices-key")


@pytest.fixture
def langsmith():
    got = []

    class Handler(BaseHTTPRequestHandler):
        def reply(self, body):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_GET(self):  # tells the client to send plain JSON
            limits = {
                "use_multipart_endpoint": False,
                "size_limit": 100,
                "size_limit_bytes": 20_000_000,
                "scale_up_nthreads_limit": 1,
                "scale_up_qsize_trigger": 1000,
                "scale_down_nempty_trigger": 4,
            }
            self.reply({"version": "0.1", "batch_ingest_config": limits})

        def do_POST(self):
            size = int(self.headers["Content-Length"])
            got.append(self.rfile.read(size).decode())
            self.reply({})

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", got
    server.shutdown()


async def chat_with_a_failing_tool(settings, llm):
    llm.script = [[("calculator", {"expression": "1/0"})], "Sorry"]
    app = create_app(settings, llm)
    async with app.router.lifespan_context(app):
        async with signed_in(app, "a@example.com") as client:
            chat = await new_chat(client)
            await say(client, chat, "Mail bob@example.com or 98765 43210, pay 10917")
    return chat  # leaving the app sends what is still waiting


async def test_replies_tools_and_errors_are_traced(settings, llm, langsmith):
    url, got = langsmith
    settings.langsmith_endpoint, settings.langsmith_api_key = url, "trace-key"
    settings.openrouter_api_key, settings.serpapi_api_key = "model-key", "prices-key"
    chat = await chat_with_a_failing_tool(settings, llm)
    sent = "".join(got)
    runs = {}
    for body in map(json.loads, got):
        for run in body.get("post", []) + body.get("patch", []):
            runs.setdefault(run["id"], {}).update(
                {k: v for k, v in run.items() if v is not None}
            )
    named = {r["name"]: r for r in runs.values() if "name" in r}
    assert named["calculator"]["error"].startswith("Error:")
    assert named["calculator"]["trace_id"] == named["Reply"]["trace_id"]
    assert chat in json.dumps(named["Reply"]["extra"])
    assert "pay 10917" in sent
    assert "bob@example.com" not in sent and "98765 43210" not in sent
    assert not any(secret in sent for secret in SECRETS)


def test_secrets_and_identity_numbers_are_masked():
    text = (
        "card 4111 1111 1111 1111, aadhaar 2345 6789 0123, PAN ABCDE1234F, "
        "key sk-or-v1-abcdefabcdefabcdef, Authorization: Bearer abc.def.ghi.jklmnop"
    )
    hidden = mask(text)
    for secret in ("4111", "6789", "ABCDE1234F", "abcdefabcdef", "jklmnop"):
        assert secret not in hidden
    assert mask("order 1234567890123 of 10917") == "order 1234567890123 of 10917"


async def test_content_can_be_hidden(settings, llm, langsmith):
    url, got = langsmith
    settings.langsmith_endpoint, settings.langsmith_api_key = url, "trace-key"
    settings.langsmith_hide_content = True
    await chat_with_a_failing_tool(settings, llm)
    sent = "".join(got)
    assert "calculator" in sent
    assert "pay 10917" not in sent and "Sorry" not in sent and "1/0" not in sent


async def test_nothing_is_sent_without_a_key(settings, llm, langsmith, monkeypatch):
    url, got = langsmith
    # Even if tracing was switched on for the whole computer.
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_ENDPOINT", url)
    monkeypatch.setenv("LANGSMITH_API_KEY", "trace-key")
    await chat_with_a_failing_tool(settings, llm)
    assert got == []
