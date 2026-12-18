"""The agents' connection to the recipes MCP server (design D9).

The tool definitions the search agent sees are read from the server, so their
names and descriptions are written in one place. The orchestrator uses the same
connection for its fixed calls: `get_recipe` and `compare_recipes`.
"""

from __future__ import annotations

import os
import sys
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastmcp import Client
from fastmcp.client.transports import StdioTransport

from tastyai.agents import tracing
from tastyai.data import settings as S
from tastyai.data.settings import Paths


class ToolsUnavailable(RuntimeError):
    """The recipes MCP server could not be reached."""


@dataclass
class ToolOutcome:
    ok: bool
    data: dict[str, Any] | None  # the tool's structured result, when ok
    text: str  # the error message, when not ok


class RecipeTools:
    """Calls the recipe tools over an open MCP session."""

    def __init__(self, client: Client):
        self.client = client
        self.calls = 0
        self._definitions: list[dict[str, Any]] | None = None

    async def definitions(self) -> list[dict[str, Any]]:
        """The server's tools, as tool definitions a model can be given."""
        if self._definitions is None:
            try:
                tools = await self.client.list_tools()
            except Exception as e:
                raise ToolsUnavailable(str(e)) from e
            self._definitions = [
                {
                    "type": "function",
                    "function": {"name": t.name, "description": t.description or "", "parameters": t.input_schema},
                }
                for t in tools
            ]
        return self._definitions

    async def call(self, name: str, arguments: dict[str, Any]) -> ToolOutcome:
        """Call a tool. A tool error is returned as an outcome; only a lost connection raises.

        Each call is recorded in the trace of the turn, whoever makes it (add-tracing D5, D13).
        """
        self.calls += 1
        with tracing.record("tool", name, input=dict(arguments)) as rec:
            try:
                result = await self.client.call_tool(name, arguments, raise_on_error=False)
            except Exception as e:
                if rec is not None:
                    rec.fail(e)
                raise ToolsUnavailable(str(e)) from e
            if result.is_error:
                text = " ".join(getattr(part, "text", "") for part in result.content).strip()
                text = text or "The tool returned an error."
                if rec is not None:
                    rec.put(output=text)
                    rec.fail(text, status="tool_error")
                return ToolOutcome(ok=False, data=None, text=text)
            data = result.structured_content or {}
            tracing.put(output=data)
            return ToolOutcome(ok=True, data=data, text="")

    async def get_recipe(self, recipe_id: str) -> dict[str, Any] | None:
        """The full record of a recipe, or None when the id is not in the catalog."""
        outcome = await self.call("get_recipe", {"recipe_id": recipe_id})
        return outcome.data if outcome.ok else None

    async def compare(self, recipe_ids: list[str]) -> dict[str, Any] | None:
        """The compare tool's result for 2 to 5 recipes, or None when the tool returned an error."""
        outcome = await self.call("compare_recipes", {"recipe_ids": list(recipe_ids)})
        return outcome.data if outcome.ok else None


def server_command(paths: Paths) -> tuple[str, list[str]]:
    return sys.executable, ["-m", "tastyai.recipes_mcp", "--data-dir", str(paths.data_dir)]


@asynccontextmanager
async def open_recipe_tools(paths: Paths, log_file: Path | None = None):
    """Start the recipes MCP server as a child process and keep one session open.

    The server is stopped when the block ends. Its log goes to `log_file`, or to
    standard error when none is given.
    """
    command, args = server_command(paths)
    transport = StdioTransport(
        command=command, args=args, env=dict(os.environ), keep_alive=False, log_file=log_file
    )
    try:
        client = Client(transport, init_timeout=S.MCP_START_TIMEOUT_S)
        await client.__aenter__()
    except Exception as e:
        raise ToolsUnavailable(f"The recipes MCP server could not be started: {e}") from e
    try:
        yield RecipeTools(client)
    finally:
        await client.__aexit__(None, None, None)
