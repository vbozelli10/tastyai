"""The recipe search agent: a model that works in a loop with the recipe tools (design D7).

    model --(tool calls)--> tools --> model ... --(submit, or the step limit)--> finish

The model decides each step after reading the result of the last one. Code keeps
a record of every recipe the tools returned and builds the final result from it
(`checks.build_result`), so the result never depends on the model's wording.
"""

from __future__ import annotations

import json
import logging
import operator
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph

from tastyai.agents import prompts, tracing
from tastyai.agents.checks import build_result, record_tool_result
from tastyai.agents.llm import BudgetExceeded, ModelCallError, call_model
from tastyai.agents.records import SearchBrief, SearchResult
from tastyai.agents.tools import RecipeTools, ToolsUnavailable
from tastyai.data import settings as S

log = logging.getLogger("tastyai.agents")

SUBMIT = "submit"
SUBMIT_TOOL = {
    "type": "function",
    "function": {
        "name": SUBMIT,
        "description": (
            "End the search and give the final recommendations, best first. "
            "Use only recipe ids that a tool returned in this run. Give an empty list when nothing fits."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "recipes": {
                    "type": "array",
                    "description": "The recommended recipes, in order of preference.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string", "description": "A recipe id returned by a tool."},
                            "reason": {"type": "string", "description": "One sentence on why it fits the brief."},
                        },
                        "required": ["id", "reason"],
                    },
                }
            },
            "required": ["recipes"],
        },
    },
}


class AgentState(TypedDict, total=False):
    brief: dict[str, Any]
    messages: Annotated[list[BaseMessage], operator.add]
    steps: int  # model decisions so far
    tool_calls: int
    ledger: dict[str, dict[str, Any]]  # every recipe a tool returned, by id
    searches: list[list[str]]  # ids returned by each search, in order
    result: dict[str, Any]


def _submitted(message: AIMessage) -> list[tuple[str, str]] | None:
    """The (id, reason) pairs of a complete submit call, or None when the message has none.

    A submit call without a list of recipes is not complete: an output that was cut
    off must never be read as "nothing fits".
    """
    call = next((c for c in message.tool_calls if c["name"] == SUBMIT), None)
    if call is None or not isinstance(call["args"].get("recipes"), list):
        return None
    pairs = []
    for item in call["args"]["recipes"]:
        if isinstance(item, dict) and item.get("id"):
            pairs.append((str(item["id"]), str(item.get("reason") or "")))
    return pairs


class SearchAgent:
    """Runs one search per brief. Keeps nothing between runs."""

    def __init__(self, model: Any, tools: RecipeTools, definitions: list[dict[str, Any]]):
        self.tools = tools
        self.tool_names = {d["function"]["name"] for d in definitions}
        self.model = model.bind_tools([*definitions, SUBMIT_TOOL])
        self.graph = self._build()

    @classmethod
    async def create(cls, model: Any, tools: RecipeTools) -> SearchAgent:
        return cls(model, tools, await tools.definitions())

    def _build(self):
        graph = StateGraph(AgentState)
        graph.add_node("model", self._model)
        graph.add_node("tools", self._tools)
        graph.add_node("finish", self._finish)
        graph.add_edge(START, "model")
        graph.add_conditional_edges("model", self._after_model, {"tools": "tools", "finish": "finish"})
        graph.add_edge("tools", "model")
        graph.add_edge("finish", END)
        return graph.compile()

    async def _model(self, state: AgentState) -> dict[str, Any]:
        response = await call_model(self.model, state["messages"], label="search-agent")
        if not response.tool_calls:
            # Nothing usable (plain text, or a tool call cut off mid-way): keep a clean message in
            # the history, and say which reminder the next node should give.
            cut_off = bool(response.invalid_tool_calls) or (
                (response.response_metadata or {}).get("finish_reason") == "length"
            )
            text = response.content if isinstance(response.content, str) and response.content.strip() else "(no tool call)"
            response = AIMessage(content=text, additional_kwargs={"cut_off": cut_off})
        return {"messages": [response], "steps": state["steps"] + 1}

    @staticmethod
    def _after_model(state: AgentState) -> str:
        if _submitted(state["messages"][-1]) is not None:
            return "finish"
        if state["steps"] >= S.SEARCH_AGENT_MAX_STEPS:
            return "finish"  # the step limit: this step's tool calls are not run
        return "tools"

    async def _tools(self, state: AgentState) -> dict[str, Any]:
        last = state["messages"][-1]
        ledger = dict(state["ledger"])
        searches = list(state["searches"])
        out: list[BaseMessage] = []
        if not last.tool_calls:
            cut_off = last.additional_kwargs.get("cut_off")
            out.append(HumanMessage(prompts.CUT_OFF_REMINDER if cut_off else prompts.NO_TOOL_CALL_REMINDER))
        for call in last.tool_calls:
            if call["name"] == SUBMIT:  # reached only when the submit call was incomplete
                content, status = prompts.INCOMPLETE_SUBMIT, "error"
            elif call["name"] not in self.tool_names:
                content, status = f"There is no tool named {call['name']}.", "error"
            else:
                outcome = await self.tools.call(call["name"], call["args"])
                if outcome.ok:
                    record_tool_result(ledger, searches, call["name"], outcome.data or {})
                    content, status = json.dumps(outcome.data, separators=(",", ":")), "success"
                else:  # the model reads the message and corrects its next call (D13)
                    content, status = outcome.text, "error"
            out.append(ToolMessage(content=content, tool_call_id=call["id"], status=status))
        return {
            "messages": out,
            "ledger": ledger,
            "searches": searches,
            "tool_calls": state["tool_calls"] + sum(c["name"] in self.tool_names for c in last.tool_calls),
        }

    async def _finish(self, state: AgentState) -> dict[str, Any]:
        brief = SearchBrief.model_validate(state["brief"])
        proposed = _submitted(state["messages"][-1])
        ledger = dict(state["ledger"])
        # At the step limit nothing more is called: only recipes already checked can be returned.
        fetch = self.tools.get_recipe if proposed is not None else None
        calls_before = self.tools.calls
        result = await build_result(
            brief, proposed, ledger, state["searches"], fetch, steps=state["steps"]
        )
        result.tool_calls = state["tool_calls"] + (self.tools.calls - calls_before)
        return {"result": result.model_dump(), "ledger": ledger}

    async def run(self, brief: SearchBrief) -> SearchResult:
        """Find recipes for a brief. Never raises: a search that cannot be done has the outcome `failed`.

        The run is recorded in the trace of the turn as one unit, with its model calls and
        tool calls under it in the order they were made (add-tracing D3, D5).
        """
        with tracing.record("agent", "search-agent-run", input=brief.model_dump()) as rec:
            result = await self._run(brief)
            if rec is not None:
                rec.put(
                    output={
                        "outcome": result.outcome,
                        "ids": [r.id for r in result.recipes],
                        "loosened": [item.model_dump() for item in result.loosened],
                    },
                    steps=result.steps,
                    tool_calls=result.tool_calls,
                )
                if result.outcome == "failed":
                    rec.fail(result.detail or "failed")
            return result

    async def _run(self, brief: SearchBrief) -> SearchResult:
        start: AgentState = {
            "brief": brief.model_dump(),
            "messages": [
                SystemMessage(prompts.SEARCH_AGENT_SYSTEM),
                HumanMessage("Brief:\n" + json.dumps(brief.model_dump(), indent=2)),
            ],
            "steps": 0,
            "tool_calls": 0,
            "ledger": {},
            "searches": [],
        }
        try:
            final = await self.graph.ainvoke(start, {"recursion_limit": 4 * S.SEARCH_AGENT_MAX_STEPS + 10})
        except ToolsUnavailable as e:
            log.error("recipe tools unavailable: %s", e)
            return SearchResult(outcome="failed", detail="The recipe tools could not be reached.")
        except (ModelCallError, BudgetExceeded) as e:
            log.error("search agent model call failed: %s", e)
            return SearchResult(outcome="failed", detail="The search model could not be reached.")
        return SearchResult.model_validate(final["result"])
