"""Helpers for the tracing tests (add-tracing D17): a sink that keeps everything, and a stand-in MCP client.

Nothing here reaches a tracing service or the search index.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from langchain_core.messages import AIMessage

from tastyai.agents.search_agent import SUBMIT_TOOL
from tastyai.agents.tools import RecipeTools
from tastyai.agents.tracing import Record, TraceLabels
from tests.conftest import MCP_ROWS

ROWS = {row["id"]: row for row in MCP_ROWS}
TOOL_DEFINITIONS = [
    {"type": "function", "function": {"name": name, "description": name, "parameters": {"type": "object"}}}
    for name in ("search_recipes", "get_recipe", "compare_recipes")
]


def costing(message: AIMessage, cost: float | None, input_tokens: int | None = None, output_tokens: int | None = None):
    """A scripted reply whose answer reports a cost (and, when given, its tokens), as OpenRouter's does."""
    meta = dict(message.response_metadata or {})
    meta["token_usage"] = {**(meta.get("token_usage") or {}), "cost": cost}
    update: dict[str, Any] = {"response_metadata": meta}
    if input_tokens is not None or output_tokens is not None:
        usage = dict(message.usage_metadata or {})
        usage.update(
            input_tokens=input_tokens or 0,
            output_tokens=output_tokens or 0,
            total_tokens=(input_tokens or 0) + (output_tokens or 0),
        )
        update["usage_metadata"] = usage
    return message.model_copy(update=update)


class KeepingSink:
    """A sink that keeps everything it is given, to see what would have been sent."""

    def __init__(self, fail_on: str | None = None, fail_at: int = 0):
        self.opened: list[tuple[str, str, Any, Any, TraceLabels | None]] = []
        self.closed: list[tuple[str, Any, Any, dict]] = []
        self.records: list[Record] = []
        self.fail_on = fail_on  # "open" or "close"
        self.fail_at = fail_at  # after how many calls of that kind
        self.calls = 0
        self.sent = 0
        self.scores: list = []

    def open(self, rec: Record, labels: TraceLabels | None) -> None:
        if self.fail_on == "open":
            self.calls += 1
            if self.calls > self.fail_at:
                raise RuntimeError("the sink broke")
        self.opened.append((rec.kind, rec.name, rec.input, rec.output, labels))
        self.records.append(rec)
        rec.handle = object()
        if labels is not None:
            rec.trace_id = f"trace-{len([o for o in self.opened if o[4] is not None])}"

    def close(self, rec: Record) -> None:
        if self.fail_on == "close":
            self.calls += 1
            if self.calls > self.fail_at:
                raise RuntimeError("the sink broke")
        self.closed.append((rec.name, rec.input, rec.output, dict(rec.metadata)))
        rec.handle = None

    def check(self, timeout_s: float) -> str:
        return ""

    def send(self, timeout_s: float) -> bool:
        self.sent += 1
        return True

    def score(self, score) -> None:
        if self.fail_on == "score":
            raise RuntimeError("the sink broke")
        self.scores.append(score)

    @property
    def labels(self) -> list[TraceLabels]:
        return [o[4] for o in self.opened if o[4] is not None]


def _result(data: Any = None, error: str | None = None):
    if error is not None:
        return SimpleNamespace(is_error=True, content=[SimpleNamespace(text=error)], structured_content=None)
    return SimpleNamespace(is_error=False, content=[], structured_content=data)


class StandInClient:
    """Stands in for the MCP client of the recipe tools: answers from the hand-written rows.

    `search_recipes` returns the rows named in `found` (all four by default); `get_recipe`
    and `compare_recipes` answer for any of them. `gone=True` loses the connection.
    """

    def __init__(
        self, found: list[str] | None = None, gone: bool = False, search_text: str | None = None, short: bool = False
    ):
        self.found = found or list(ROWS)
        self.gone = gone
        self.search_text = search_text  # a search result with one very long field
        self.short = short  # search results without ingredients and directions, as the real tool gives
        self.asked: list[tuple[str, dict[str, Any]]] = []

    async def call_tool(self, name: str, arguments: dict[str, Any], raise_on_error: bool = False):
        self.asked.append((name, dict(arguments)))
        if self.gone:
            raise ConnectionError("the server is gone")
        if name == "search_recipes":
            limit = arguments.get("limit")
            if isinstance(limit, int) and not 1 <= limit <= 25:
                return _result(error="limit must be between 1 and 25")
            recipes = [ROWS[i] for i in self.found]
            if self.short:
                recipes = [{k: v for k, v in r.items() if k not in ("ingredients", "directions")} for r in recipes]
            if self.search_text is not None:
                recipes = [{**recipes[0], "description": self.search_text}]
            return _result({"recipes": recipes})
        if name == "get_recipe":
            row = ROWS.get(arguments.get("recipe_id"))
            return _result(row) if row else _result(error="No recipe with that id.")
        if name == "compare_recipes":
            from tastyai.recipes_mcp.models import compare

            return _result(compare([ROWS[i] for i in arguments["recipe_ids"] if i in ROWS]).model_dump())
        return _result(error=f"unknown tool {name}")


def stand_in_tools(**options: Any) -> tuple[RecipeTools, StandInClient]:
    client = StandInClient(**options)
    tools = RecipeTools(client)  # type: ignore[arg-type]
    tools._definitions = list(TOOL_DEFINITIONS)
    return tools, client


__all__ = ["KeepingSink", "ROWS", "StandInClient", "SUBMIT_TOOL", "costing", "stand_in_tools"]
