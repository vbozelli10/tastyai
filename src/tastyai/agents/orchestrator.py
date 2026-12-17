"""The orchestrator: owns the conversation state and decides what each message needs (design D3, D4).

One turn is a small graph with a fixed shape:

    understand --> respond            answer, ask, decline (and failures)
               \\-> search            one run of the search agent, then the suggestions
               \\-> present           the chosen recipe, written out in full
               \\-> compare           a question about recipes already shown

The first step is one model call with structured output. What follows is decided
by code from its `action`, so a turn has a known maximum number of model calls.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from tastyai.agents import comparison, prompts, render
from tastyai.agents.llm import (
    BudgetExceeded,
    CallCounter,
    ModelCallError,
    StructuredOutputError,
    bind_record,
    call_structured,
)
from tastyai.agents.records import (
    ConversationState,
    Preferences,
    RecipeFacts,
    ReplyText,
    SearchBrief,
    SearchResult,
    Understanding,
    build_brief,
    new_state,
)
from tastyai.agents.tools import RecipeTools, ToolsUnavailable
from tastyai.data import settings as S

log = logging.getLogger("tastyai.agents")

SearchRunner = Callable[[SearchBrief], Awaitable[SearchResult]]
SEARCHING = "searching"
TURN_STEPS = ("respond", "search", "present", "compare")  # what can follow the understand step


@dataclass
class Turn:
    """What one message from the person led to."""

    reply: str
    action: str
    model_calls: int
    search_runs: int
    brief: SearchBrief | None = None
    result: SearchResult | None = None
    compared: tuple[str, ...] = ()  # the ids whose values a comparison reply gives
    aspect: str = ""  # what a comparison question was about


def _recipe_line(recipe: dict[str, Any], position: int | None) -> str:
    nutrition = (
        f"{recipe['kcal']} kcal, {recipe['carbs_g']} g carbs per serving"
        if recipe.get("nutrition_known")
        else "nutrition unknown"
    )
    label = f"{position}." if position is not None else "-"
    known = recipe.get("time_known") and recipe.get("total_minutes") is not None
    time = f"{recipe['total_minutes']} min" if known else "time unknown"  # no number for the model to repeat
    return f"{label} id {recipe['id']}: {recipe['title']} - {time}, {nutrition}"


def state_summary(state: ConversationState) -> str:
    """The named values of the conversation state, as text for the model (design D4)."""
    shown = state.get("shown", [])
    latest = state.get("last_suggested", [])
    by_id = {r["id"]: r for r in shown}
    lines = ["Preferences so far:", json.dumps(state.get("preferences") or Preferences().model_dump())]
    lines.append("")
    if latest:
        lines.append("Latest suggestions, in the order shown:")
        lines += [_recipe_line(by_id[i], n) for n, i in enumerate(latest, start=1) if i in by_id]
    earlier = [r for r in shown if r["id"] not in latest]
    if earlier:
        lines.append("Recipes shown earlier:")
        lines += [_recipe_line(r, None) for r in earlier]
    if not shown:
        lines.append("Recipes shown so far: none")
    lines.append(f"Recipe chosen: {state.get('chosen_id') or 'none'}")
    return "\n".join(lines)


def recent_messages(state: ConversationState) -> list[BaseMessage]:
    """The newest messages the model sees, the new one included, starting with one from the person."""
    turns = [*state.get("messages", []), {"role": "user", "content": state["user_message"]}]
    window = turns[-S.MESSAGE_WINDOW :]
    while window and window[0]["role"] != "user":
        window = window[1:]
    return [
        HumanMessage(m["content"]) if m["role"] == "user" else AIMessage(m["content"]) for m in window
    ]


class Conversation:
    """One session: send messages, get replies. The state lives here and nowhere else."""

    def __init__(
        self,
        model: Any,
        search: SearchRunner,
        tools: RecipeTools,
        *,
        session_id: str | None = None,
        on_event: Callable[[str], None] | None = None,
    ):
        self.search = search
        self.tools = tools
        self.on_event = on_event
        self.understand_model = bind_record(
            model, Understanding, "understand", "Record what this message needs and the updated preferences."
        )
        self.reply_model = bind_record(
            model, ReplyText, "write_reply", "Give the sentences that go around the text another step writes."
        )
        self.config = {"configurable": {"thread_id": session_id or uuid.uuid4().hex}}
        self.graph = self._build()

    # ------------------------------------------------------------------ graph

    def _build(self):
        graph = StateGraph(ConversationState)
        graph.add_node("understand", self._understand)
        graph.add_node("respond", self._respond)
        graph.add_node("search", self._search)
        graph.add_node("present", self._present)
        graph.add_node("compare", self._compare)
        graph.add_edge(START, "understand")
        graph.add_conditional_edges("understand", self._route, {node: node for node in TURN_STEPS})
        for node in TURN_STEPS:
            graph.add_edge(node, END)
        return graph.compile(checkpointer=InMemorySaver())

    @staticmethod
    def _route(state: ConversationState) -> str:
        return state["action"] if state["action"] in ("search", "present", "compare") else "respond"

    @staticmethod
    def _close(state: ConversationState, reply: str) -> dict[str, Any]:
        """End the turn: the reply, and both messages added to the history."""
        return {
            "reply": reply,
            "messages": [
                {"role": "user", "content": state["user_message"]},
                {"role": "assistant", "content": reply},
            ],
        }

    # ------------------------------------------------------------------ steps

    async def _understand(self, state: ConversationState) -> dict[str, Any]:
        counter = CallCounter(limit=S.ORCHESTRATOR_MAX_MODEL_CALLS)
        messages = [
            SystemMessage(prompts.ORCHESTRATOR_SYSTEM + "\nConversation state\n" + state_summary(state)),
            *recent_messages(state),
        ]
        try:
            understanding = await call_structured(
                self.understand_model,
                messages,
                Understanding,
                name="understand",
                label="orchestrator-understand",
                counter=counter,
            )
        except StructuredOutputError:
            return {"action": "rephrase", "reply": render.REPHRASE, "model_calls": counter.used}
        except (ModelCallError, BudgetExceeded):
            return {"action": "error", "reply": render.MODEL_FAILED, "model_calls": counter.used}

        update: dict[str, Any] = {
            "action": understanding.action,
            "preferences": understanding.preferences.model_dump(),
            "reply": understanding.reply.strip(),
            "model_calls": counter.used,
        }
        if understanding.action == "compare":
            # A comparison must not change the next search: the preferences returned are ignored (D8).
            del update["preferences"]
            update.update(
                reply="",
                compare_ids=list(understanding.compare_ids),
                aspect=understanding.aspect,
                other_aspect=understanding.other_aspect,
            )
        elif understanding.action == "present":
            shown_ids = {r["id"] for r in state.get("shown", [])}
            if understanding.chosen_id in shown_ids:
                update["pending_choice"] = understanding.chosen_id
            else:  # only a recipe that was shown can be chosen
                update.update(action="ask", reply=render.WHICH_RECIPE)
        elif understanding.action != "search" and not update["reply"]:
            update["reply"] = render.FALLBACK_ANSWER
        return update

    async def _respond(self, state: ConversationState) -> dict[str, Any]:
        return self._close(state, state["reply"])

    async def _search(self, state: ConversationState) -> dict[str, Any]:
        preferences = Preferences.model_validate(state["preferences"])
        shown = list(state.get("shown", []))
        brief = build_brief(preferences, shown, state["user_message"])
        if self.on_event:
            self.on_event(SEARCHING)
        try:
            result = await self.search(brief)
        except Exception:
            log.exception("the search agent raised")
            result = SearchResult(outcome="failed", detail="The search could not be done.")

        update: dict[str, Any] = {
            "brief": brief.model_dump(),
            "result": result.model_dump(),
            "search_runs": state.get("search_runs", 0) + 1,
        }
        if result.outcome == "failed":
            reply = render.SEARCH_FAILED
        elif not result.recipes:
            reply = render.nothing_found_reply(preferences)
        else:
            counter = CallCounter(limit=S.ORCHESTRATOR_MAX_MODEL_CALLS, used=state.get("model_calls", 0))
            opening, closing = await self._sentences(state, result, counter)
            reply = render.suggestions_reply(opening, result, closing)
            known = {r["id"] for r in shown}
            shown += [
                RecipeFacts.model_validate(r.model_dump()).model_dump()
                for r in result.recipes
                if r.id not in known
            ]
            update.update(
                shown=shown, last_suggested=[r.id for r in result.recipes], model_calls=counter.used
            )
        return {**update, **self._close(state, reply)}

    async def _sentences(
        self, state: ConversationState, result: SearchResult, counter: CallCounter
    ) -> tuple[str, str]:
        """The opening and closing around the suggestions. Falls back to fixed text when the model cannot be used."""
        note = " Some limits had to be loosened; that is explained separately." if result.loosened else ""
        messages = [
            SystemMessage(prompts.REPLY_SYSTEM),
            HumanMessage(
                f"The person wrote: {state['user_message']}\n\n"
                f"{len(result.recipes)} recipes were found and will be listed.{note}"
            ),
        ]
        try:
            text = await call_structured(
                self.reply_model,
                messages,
                ReplyText,
                name="write_reply",
                label="orchestrator-reply",
                counter=counter,
                attempts=1,
            )
        except (StructuredOutputError, ModelCallError, BudgetExceeded):
            return render.DEFAULT_OPENING, render.DEFAULT_CLOSING
        return text.opening, text.closing

    async def _compare(self, state: ConversationState) -> dict[str, Any]:
        """Answer a question about recipes already shown (add-recipe-comparison, design D1 to D9).

        Writes the reply and the two messages, nothing else: the preferences, the
        recipes shown, the latest suggestions and the recipe chosen stay as they were.
        """
        aspect = state.get("aspect") or "all"
        selection = comparison.select(state.get("compare_ids") or [], state.get("shown", []), aspect)
        if selection.kind == "nothing_shown":
            return self._close(state, render.NOTHING_TO_COMPARE)
        if selection.kind == "unsupported":
            return self._close(state, comparison.cannot_compare_reply(state.get("other_aspect") or ""))
        if selection.kind == "unclear":
            return self._close(state, render.WHICH_TO_COMPARE)

        ids = list(selection.ids)
        try:
            if selection.kind == "one":
                record = await self.tools.get_recipe(ids[0])
                body = comparison.single_text(record, aspect) if record else None
            else:
                compared = await self.tools.compare(ids)
                body = comparison.comparison_text(compared, aspect) if compared else None
        except ToolsUnavailable:
            body = None
        if body is None:
            return self._close(state, render.COMPARE_FAILED)

        counter = CallCounter(limit=S.COMPARISON_MAX_MODEL_CALLS, used=state.get("model_calls", 0))
        opening, closing = await self._comparison_sentences(state, body, counter)
        reply = render.comparison_reply(opening, body, closing)
        return {"compared": ids, "model_calls": counter.used, **self._close(state, reply)}

    async def _comparison_sentences(
        self, state: ConversationState, body: str, counter: CallCounter
    ) -> tuple[str, str]:
        """The opening and closing around a comparison: no digit gets through (D6), and no call over the limit (D7)."""
        fixed = render.DEFAULT_COMPARISON_OPENING, render.DEFAULT_COMPARISON_CLOSING
        if counter.limit is not None and counter.used >= counter.limit:
            return fixed  # the understand step needed its retry
        messages = [
            SystemMessage(prompts.COMPARISON_REPLY_SYSTEM),
            HumanMessage(
                f"The person wrote: {state['user_message']}\n\n"
                f"Their preferences: {json.dumps(state.get('preferences') or Preferences().model_dump())}\n\n"
                f"The comparison that will be shown between your two sentences:\n{body}"
            ),
        ]
        try:
            text = await call_structured(
                self.reply_model,
                messages,
                ReplyText,
                name="write_reply",
                label="orchestrator-compare-reply",
                counter=counter,
                attempts=1,
            )
        except (StructuredOutputError, ModelCallError, BudgetExceeded):
            return fixed
        return (
            comparison.without_numbers(text.opening, fixed[0]),
            comparison.without_numbers(text.closing, fixed[1]),
        )

    async def _present(self, state: ConversationState) -> dict[str, Any]:
        recipe_id = state["pending_choice"]
        try:
            record = await self.tools.get_recipe(recipe_id)
        except ToolsUnavailable:
            record = None
        if record is None:
            return self._close(state, render.RECIPE_UNAVAILABLE)
        return {"chosen_id": recipe_id, **self._close(state, render.full_recipe(record))}

    # ------------------------------------------------------------------ use

    async def send(self, text: str) -> Turn:
        """Handle one message from the person and return the reply."""
        turn_input = {
            "user_message": text,
            "action": "",
            "reply": "",
            "pending_choice": None,
            "compare_ids": [],
            "aspect": "",
            "other_aspect": "",
            "compared": [],
            "brief": None,
            "result": None,
            "model_calls": 0,
            "search_runs": 0,
        }
        values = await self.graph.ainvoke(turn_input, self.config)
        return Turn(
            reply=values["reply"],
            action=values["action"],
            model_calls=values["model_calls"],
            search_runs=values["search_runs"],
            brief=SearchBrief.model_validate(values["brief"]) if values.get("brief") else None,
            result=SearchResult.model_validate(values["result"]) if values.get("result") else None,
            compared=tuple(values.get("compared") or ()),
            aspect=values.get("aspect") or "",
        )

    async def state(self) -> dict[str, Any]:
        """The conversation state: messages, preferences, recipes shown and the recipe chosen."""
        snapshot = await self.graph.aget_state(self.config)
        return {**new_state(), **snapshot.values}
