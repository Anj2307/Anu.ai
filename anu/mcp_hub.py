"""Connections to external MCP servers listed in mcp_servers.json.

Only the person running Anu can add servers, because a server may start programs
or reach internal addresses. Tools that can change something are never run
directly: they wait for the user's approval.
"""

import asyncio
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import Client, StdioServerParameters

log = logging.getLogger(__name__)
CALL_TIMEOUT = 60
MAX_RESULT = 12_000


def expand(value):
    """Replace ${NAME} with environment variables, so keys stay out of the file."""
    if isinstance(value, str):
        return re.sub(r"\$\{(\w+)\}", lambda m: os.environ.get(m[1], ""), value)
    if isinstance(value, list):
        return [expand(v) for v in value]
    if isinstance(value, dict):
        return {k: expand(v) for k, v in value.items()}
    return value


def result_text(result) -> str:
    parts = [getattr(block, "text", f"[{block.type}]") for block in result.content]
    if not parts and result.structured_content:
        parts = [json.dumps(result.structured_content)]
    text = "\n".join(parts)[:MAX_RESULT]
    return f"Error: {text}" if result.is_error else text


class McpServer:
    """Keeps one connection open, reconnecting with increasing delays."""

    def __init__(self, name: str, config: dict, target=None):
        self.name = name
        self.config = config
        self.auto_approve = set(config.get("auto_approve", []))
        self.tools: list = []
        self.error = "connecting"
        self._target = target
        self._client = None
        self._broken = asyncio.Event()
        self._task: asyncio.Task | None = None

    def start(self):
        self._task = asyncio.create_task(self._run())

    async def stop(self):
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    @asynccontextmanager
    async def _connect(self):
        config = expand(self.config)
        if self._target is not None:
            target = self._target
        elif "command" in config:
            target = StdioServerParameters(
                command=config["command"],
                args=config.get("args", []),
                env=config.get("env"),
            )
        elif config.get("headers"):
            from mcp.client.streamable_http import (
                create_mcp_http_client,
                streamable_http_client,
            )

            async with create_mcp_http_client(headers=config["headers"]) as http:
                transport = streamable_http_client(config["url"], http_client=http)
                async with Client(transport) as client:
                    yield client
            return
        else:
            target = config["url"]
        async with Client(target) as client:
            yield client

    async def _run(self):
        # One task opens and closes the connection, as its cancel scopes require.
        delay = 2
        while True:
            try:
                async with self._connect() as client:
                    tools, cursor = [], None
                    while True:
                        page = await client.list_tools(cursor=cursor)
                        tools += page.tools
                        cursor = page.next_cursor
                        if not cursor:
                            break
                    self.tools, self._client, self.error = tools, client, ""
                    self._broken.clear()
                    delay = 2
                    log.info("MCP server %s: %d tools", self.name, len(tools))
                    await self._broken.wait()
            except Exception as exc:
                log.warning("MCP server %s: %s", self.name, exc)
            self._client, self.tools, self.error = None, [], "not connected"
            await asyncio.sleep(delay)
            delay = min(delay * 2, 120)

    async def call(self, tool: str, args: dict) -> str:
        if self._client is None:
            raise ConnectionError(f"The {self.name} server is not connected.")
        try:
            result = await self._client.call_tool(
                tool, args, read_timeout_seconds=CALL_TIMEOUT
            )
        except Exception:
            try:
                await asyncio.wait_for(self._client.list_tools(cache_mode="refresh"), 5)
            except Exception:
                self._broken.set()
            raise
        return result_text(result)

    def needs_approval(self, tool) -> bool:
        read_only = tool.annotations and tool.annotations.read_only_hint
        return not read_only and tool.name not in self.auto_approve


class McpHub:
    def __init__(self, servers: list[McpServer] | None = None):
        self.servers = {s.name: s for s in servers or []}

    @classmethod
    def from_file(cls, path: Path) -> "McpHub":
        if not path.exists():
            return cls()
        try:
            servers = json.loads(path.read_text("utf-8"))["servers"]
        except (ValueError, KeyError) as exc:
            raise SystemExit(f"{path} is not valid: {exc!r}")
        return cls([McpServer(name, config) for name, config in servers.items()])

    def start(self):
        for server in self.servers.values():
            server.start()

    async def stop(self):
        await asyncio.gather(*(s.stop() for s in self.servers.values()))

    def tools(self):
        """Yield (unique tool name, server, tool)."""
        seen = set()
        for server in self.servers.values():
            for tool in server.tools:
                name = re.sub(r"\W", "_", f"mcp_{server.name}_{tool.name}")[:60]
                while name in seen:
                    name += "_"
                seen.add(name)
                yield name, server, tool

    def status(self) -> list[dict]:
        return [
            {
                "name": s.name,
                "connected": not s.error,
                "error": s.error,
                "tools": [
                    {
                        "name": t.name,
                        "description": (t.description or "")[:200],
                        "needs_approval": s.needs_approval(t),
                    }
                    for t in s.tools
                ],
            }
            for s in self.servers.values()
        ]
