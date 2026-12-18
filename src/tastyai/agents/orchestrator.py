"""The orchestrator: owns the conversation state and decides what each message needs (design D3, D4).

One turn is a small graph with a fixed shape:

    understand --> respond  --\\           answer, ask, decline (and failures)
               \\-> search  ---> localize   one run of the search agent, then the suggestions
               \\-> present --/            the chosen recipe, written out in full
               \\-> compare -/             a question about recipes already shown

               \\-> memory  -/             a message about what is remembered: show it, or forget it

    present --> illustrate                the image of the chosen recipe, while the reply is translated
    localize --> remember                 save what the turn learned about the person, when it changed

The first step is one model call with structured output. What follows is decided
by code from its `action`, so a turn has a known maximum number of model calls.
The last step, `localize`, translates a reply that code wrote when the conversation
is not in English, and ends the turn (add-language-detection, design D5).
`illustrate` asks for the image of a recipe that was just presented, and for nothing
else: it is a plain function call, not a decision of a model (add-recipe-image, D1, D2).

The conversation state lasts one session. Between sessions a few typed values are
kept for the person in a file (`memory.py`): they are read once, before the first
message, and saved by the last step, `remember`, with no model call
(add-session-memory, design D1, D6, D7).

Each turn is recorded as a trace: every node is a step, and what a step calls is
recorded under it (`tracing.py`). A turn reports what it used whether or not it is
traced (add-tracing, design D1, D3, D7).
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from tastyai.agents import comparison, language, prompts, render, tracing
from tastyai.agents.image import ImageResult
from tastyai.agents.memory import MemoryStore, Remembered, Snapshot, clean_name, one_line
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
from tastyai.agents.tracing import Record, TraceLabels, TraceReport, Tracer, Usage
from tastyai.data import settings as S

log = logging.getLogger("tastyai.agents")

SearchRunner = Callable[[SearchBrief], Awaitable[SearchResult]]
Illustrate = Callable[[dict[str, Any]], Awaitable[ImageResult]]  # a catalog record in, an image result out
SEARCHING = "searching"
TURN_STEPS = ("respond", "search", "present", "compare", "memory")  # what can follow the understand step


@dataclass(frozen=True)
class MemoryReport:
    """What happened to the person's memory in one turn (add-session-memory D15)."""

    status: str = "off"  # saved, unchanged, off (the conversation has no memory) or failed
    reason: str = ""  # of a failure: unreadable, newer_version, not_writable, locked, error
    request: str = ""  # show or forget, when the message was about the memory


@dataclass(frozen=True)
class Welcome:
    """The first thing the assistant says in a session, before any message (add-session-memory D11)."""

    text: str
    returning: bool  # something is remembered about the person, and the text lists it
    language: str = S.DEFAULT_LANGUAGE  # the language the session starts in
    translated: bool = False
    translation_calls: int = 0
    english_lines: int = 0  # lines of the translated welcome sent in English (fix-evaluation-findings D1)
    english_text: str = ""  # what code wrote, before translation
    usage: Usage = field(default_factory=lambda: tracing.NO_USAGE)  # what the start used (add-tracing D7)
    trace: TraceReport = field(default_factory=TraceReport)  # the trace of the start, when one was recorded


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
    language: str = S.DEFAULT_LANGUAGE  # the conversation language after this message
    translated: bool = False  # the reply is a translation of what code wrote
    translation_calls: int = 0  # counted apart from model_calls
    english_lines: int = 0  # lines of a translated reply sent in English, because they failed the check
    english_reply: str = ""  # what code wrote, before translation; empty when the model wrote the reply
    image: ImageResult | None = None  # the image of the recipe chosen this turn; None when none was asked for
    memory: MemoryReport = field(default_factory=MemoryReport)  # what happened to the person's memory
    usage: Usage = field(default_factory=Usage)  # what the turn used: every model call, tokens, cost (add-tracing D7)
    trace: TraceReport = field(default_factory=TraceReport)  # whether the turn was traced, and its trace id
    record: Record | None = field(default=None, repr=False)  # the record of the turn, as a tree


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
    lines = [f"Conversation language: {state.get('language') or S.DEFAULT_LANGUAGE}", ""]
    lines += ["Preferences so far:", json.dumps(state.get("preferences") or Preferences().model_dump())]
    lines.append("")
    if latest:
        lines.append("Latest suggestions, in the order shown:")
        lines += [_recipe_line(by_id[i], n) for n, i in enumerate(latest, start=1) if i in by_id]
        times = [
            by_id[i]["total_minutes"]
            for i in latest
            if i in by_id and by_id[i].get("time_known") and by_id[i].get("total_minutes") is not None
        ]
        if times:  # worked out by code, so "something quicker" does not depend on the model finding it
            lines.append(f"Fastest of the latest suggestions: {min(times)} min")
    earlier = [r for r in shown if r["id"] not in latest]
    if earlier:
        lines.append("Recipes shown earlier:")
        lines += [_recipe_line(r, None) for r in earlier]
    if not shown:
        lines.append("Recipes shown so far: none")
    lines.append(f"Recipe chosen: {state.get('chosen_id') or 'none'}")
    lines += remembered_summary(state)
    return "\n".join(lines)


def remembered_summary(state: ConversationState) -> list[str]:
    """What the model is told about earlier sessions: the recipes chosen and the last session (D9).

    Nothing for a person with nothing of that remembered. The restrictions and the
    ingredients to avoid are not here: they are preferences of the session already.
    """
    remembered = state.get("remembered") or {}
    shown = {r["id"] for r in state.get("shown", [])}
    chosen = [r for r in remembered.get("chosen") or [] if r["id"] not in shown][: S.MEMORY_CHOSEN_SHOWN]
    session_id = state.get("session_id")
    last = next(
        (s for s in remembered.get("sessions") or [] if s["session_id"] != session_id and s.get("description")), None
    )
    if not chosen and last is None:
        return []
    lines = ["", "Remembered from earlier sessions (the person was told this when the session started):"]
    if chosen:
        lines.append("Recipes chosen earlier, most recent first:")
        lines += [f"- id {r['id']}: {r['title']} (chosen {r['chosen_at'][:10]})" for r in chosen]
    if last:
        lines.append(f'Last session, {last["started_at"][:10]}: looked for "{last["description"]}"')
    return lines


def memory_profile(preferences: Preferences, conversation_language: str) -> dict[str, Any]:
    """The values of the state that a save replaces in the memory (D2, D8)."""
    return Snapshot(
        low_carb=preferences.low_carb,
        vegetarian=preferences.vegetarian,
        dairy_free=preferences.dairy_free,
        avoid_ingredients=preferences.avoid_ingredients,
        language=conversation_language,
    ).profile()


def recent_messages(state: ConversationState) -> list[BaseMessage]:
    """The newest messages the model sees, the new one included, starting with one from the person."""
    turns = [*state.get("messages", []), {"role": "user", "content": state["user_message"]}]
    window = turns[-S.MESSAGE_WINDOW :]
    while window and window[0]["role"] != "user":
        window = window[1:]
    return [
        HumanMessage(m["content"]) if m["role"] == "user" else AIMessage(m["content"]) for m in window
    ]


def step_record(name: str, update: dict[str, Any], state: ConversationState) -> tuple[Any, dict[str, Any]]:
    """What a step decided, for its record (add-tracing D5): (its output, values kept with content off)."""
    values: dict[str, Any] = {}
    output: Any = None
    if name == "understand":
        values.update(action=update.get("action", ""), language=update.get("language", state.get("language", "")))
        output = {"action": update.get("action", ""), "preferences": update.get("preferences")}
    elif name == "search":
        result = update.get("result") or {}
        values.update(outcome=result.get("outcome", ""), recipes=len(result.get("recipes") or []))
        output = {"outcome": result.get("outcome", ""), "ids": [r.get("id") for r in result.get("recipes") or []]}
    elif name == "present":
        output = {"chosen_id": update.get("chosen_id") or state.get("pending_choice")}
    elif name == "compare":
        values.update(aspect=state.get("aspect") or "")
        output = {"ids": list(update.get("compared") or [])}
    elif name == "localize":
        values.update(
            translated=bool(update.get("translated")),
            translation_calls=update.get("translation_calls") or 0,
            english_lines=update.get("english_lines") or 0,
        )
    elif name == "illustrate":
        image = update.get("image") or {}
        values.update(image_status=image.get("status", "none"))
    elif name in ("remember", "memory"):
        memory = update.get("memory") or {}
        if memory:
            values.update(
                memory_status=memory.get("status", ""),
                memory_reason=memory.get("reason", ""),
                memory_request=memory.get("request", ""),
            )
    return output, values


class Conversation:
    """One session: send messages, get replies. The state lives here and nowhere else.

    With a `memory`, the session starts from what is remembered for `user` and saves
    what it learns about them. Without one it reads and writes nothing.
    """

    def __init__(
        self,
        model: Any,
        search: SearchRunner,
        tools: RecipeTools,
        *,
        session_id: str | None = None,
        on_event: Callable[[str], None] | None = None,
        translator: Any | None = None,
        illustrator: Illustrate | None = None,
        memory: MemoryStore | None = None,
        user: str = S.MEMORY_DEFAULT_USER,
        tracer: Tracer | None = None,
    ):
        self.tracer = tracer or Tracer()  # without one, turns are recorded into memory only, and not sent
        self.memory = memory  # without one, the conversation runs with memory switched off
        self.user = clean_name(user) if memory is not None else user
        self.search = search
        self.tools = tools
        self.on_event = on_event
        self.illustrator = illustrator  # without one, the conversation runs with images switched off
        self.translator = translator or model  # without one, the orchestrator's model translates (D8)
        self.understand_model = bind_record(
            model, Understanding, "understand", "Record what this message needs and the updated preferences."
        )
        self.reply_model = bind_record(
            model, ReplyText, "write_reply", "Give the sentences that go around the text another step writes."
        )
        self.session_id = session_id or uuid.uuid4().hex
        self.config = {"configurable": {"thread_id": self.session_id}}
        self.graph = self._build()
        self._seed: dict[str, Any] | None = None  # what the session starts from; given to the graph with the first message
        self._welcome: Welcome | None = None

    # ------------------------------------------------------------------ graph

    def _build(self):
        graph = StateGraph(ConversationState)
        self.steps: list[str] = []  # the nodes, each recorded as a step of the turn (add-tracing D3)
        for name, work in (
            ("understand", self._understand),
            ("respond", self._respond),
            ("search", self._search),
            ("present", self._present),
            ("compare", self._compare),
            ("memory", self._memory),
            ("localize", self._localize),
            ("remember", self._remember),
            ("illustrate", self._illustrate),
        ):
            graph.add_node(name, self._step(name, work))
            self.steps.append(name)
        graph.add_edge(START, "understand")
        graph.add_conditional_edges("understand", self._route, {node: node for node in TURN_STEPS})
        for node in TURN_STEPS:
            graph.add_edge(node, "localize")
        graph.add_edge("localize", "remember")
        graph.add_edge("remember", END)
        # The image and the translation start together: the turn takes the longer of the two (D2).
        graph.add_edge("present", "illustrate")
        graph.add_edge("illustrate", END)
        return graph.compile(checkpointer=InMemorySaver())

    @staticmethod
    def _step(name: str, work: Callable[[ConversationState], Awaitable[dict[str, Any]]]):
        """A node of the turn that is recorded as a step, with what it decided (add-tracing D3, D5)."""

        async def step(state: ConversationState) -> dict[str, Any]:
            with tracing.record("step", name) as rec:
                update = await work(state)
                if rec is not None:
                    try:
                        output, values = step_record(name, update, state)
                        rec.put(output=output, **values)
                    except Exception as e:  # what a step decided is kept; never at the cost of the turn
                        log.debug("step %s not recorded: %s", name, e)
                return update

        step.__name__ = name
        return step

    @staticmethod
    def _route(state: ConversationState) -> str:
        return state["action"] if state["action"] in ("search", "present", "compare", "memory") else "respond"

    @staticmethod
    def _close(state: ConversationState, reply: str, keep: Any = (), written: Any = ()) -> dict[str, Any]:
        """A reply that code wrote, in English, with the titles and links a translation must keep.

        `written` holds the opening and closing when the model wrote them: it is asked for
        English, and writes them in the person's language often enough that they may stay.
        The `localize` step sends the reply, translated when the conversation is in another language.
        """
        return {
            "reply": reply,
            "reply_by_code": True,
            "keep": [phrase for phrase in keep if phrase],
            "written": [sentence for sentence in written if sentence and sentence.strip() not in render.FIXED_SENTENCES],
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
        except StructuredOutputError:  # the conversation language stays as it was (D2)
            return {"action": "rephrase", "model_calls": counter.used, **self._close(state, render.REPHRASE)}
        except (ModelCallError, BudgetExceeded):
            return {"action": "error", "model_calls": counter.used, **self._close(state, render.MODEL_FAILED)}

        update: dict[str, Any] = {
            "action": understanding.action,
            "preferences": understanding.preferences.model_dump(),
            "reply": understanding.reply.strip(),
            "reply_by_code": False,  # the model wrote it, in the person's language (D4)
            "model_calls": counter.used,
            "language": language.conversation_language(state.get("language"), understanding.language),
        }
        if understanding.action == "search":
            update["recipes_asked"] = understanding.recipes_wanted  # for this search only (fix D5)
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
            known = {r["id"] for r in state.get("shown", [])}
            known |= {r["id"] for r in (state.get("remembered") or {}).get("chosen") or []}
            if understanding.chosen_id in known:
                update["pending_choice"] = understanding.chosen_id
            else:  # only a recipe that was shown, or chosen in an earlier session, can be chosen
                update.update(action="ask", **self._close(state, render.WHICH_RECIPE))
        elif understanding.action == "memory":
            # A message about the memory changes no preference: code writes the reply, and deletes (D12).
            del update["preferences"]
            update.update(reply="", memory_request=understanding.memory_request or "show")
        elif understanding.action != "search" and not update["reply"]:
            update.update(self._close(state, render.FALLBACK_ANSWER))
        elif understanding.action == "ask":
            # One clarifying question, whatever the model wrote (add-recipe-image D16).
            update["reply"] = render.first_question(update["reply"])
        return update

    async def _respond(self, state: ConversationState) -> dict[str, Any]:
        """Answer, ask, decline and failures: the understand step already holds the reply."""
        return {"reply": state["reply"]}

    async def _search(self, state: ConversationState) -> dict[str, Any]:
        preferences = Preferences.model_validate(state["preferences"])
        shown = list(state.get("shown", []))
        asked = state.get("recipes_asked")
        brief = build_brief(preferences, shown, state["user_message"], asked)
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
            **self._active(),
        }
        keep: list[str] = []
        written: tuple[str, ...] = ()
        if result.outcome == "failed":
            reply = render.SEARCH_FAILED
        elif not result.recipes:
            reply = render.nothing_found_reply(preferences)
        else:
            keep = [r.title for r in result.recipes]
            counter = CallCounter(limit=S.ORCHESTRATOR_MAX_MODEL_CALLS, used=state.get("model_calls", 0))
            written = await self._sentences(state, result, counter)
            reply = render.suggestions_reply(written[0], result, written[1], asked)
            known = {r["id"] for r in shown}
            shown += [
                RecipeFacts.model_validate(r.model_dump()).model_dump()
                for r in result.recipes
                if r.id not in known
            ]
            update.update(
                shown=shown, last_suggested=[r.id for r in result.recipes], model_calls=counter.used
            )
        return {**update, **self._close(state, reply, keep, written)}

    async def _sentences(
        self, state: ConversationState, result: SearchResult, counter: CallCounter
    ) -> tuple[str, str]:
        """The opening and closing around the suggestions. Falls back to fixed text when the model cannot be used."""
        note = " Some limits had to be loosened; that is explained separately." if result.loosened else ""
        messages = [
            SystemMessage(prompts.REPLY_SYSTEM),
            HumanMessage(
                f"The person wrote: {state['user_message']}\n\n"
                f"{len(result.recipes)} recipes were found and will be listed.{note}\n\n"
                "Write both sentences in English."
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
        titles = [r["title"] for r in state.get("shown", []) if r["id"] in ids]
        return {"compared": ids, "model_calls": counter.used, **self._close(state, reply, titles, (opening, closing))}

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
                f"The comparison that will be shown between your two sentences:\n{body}\n\n"
                "Write both sentences in English."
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
        keep = [record.get("title"), record.get("link")]
        return {
            "chosen_id": recipe_id,
            "presented": record,  # for the image step: the record is not read a second time
            **self._active(),
            **self._close(state, render.full_recipe(record), keep),
        }

    async def _illustrate(self, state: ConversationState) -> dict[str, Any]:
        """Ask for the image of the recipe that was just presented (add-recipe-image D1, D2).

        This step writes the image result and nothing else: never the reply, the
        messages or the recipe chosen. A failed image is a result like any other.
        """
        record = state.get("presented")
        if record is None or self.illustrator is None:
            return {"image": None}
        try:
            result = await self.illustrator(record)
        except Exception as e:  # the image function does not raise; a stand-in or a bug might
            log.warning("image step failed for recipe %s: %s", record.get("id"), e)
            result = ImageResult(status="failed", reason="error", detail=type(e).__name__)
        return {"image": result.model_dump()}

    def _active(self) -> dict[str, Any]:
        """A search was made or a recipe chosen: from now on the session has a record in the memory (D7)."""
        return {"session_active": True} if self.memory is not None else {}

    async def _memory(self, state: ConversationState) -> dict[str, Any]:
        """Answer a message about the memory: list what is remembered, or delete it (add-session-memory D12).

        Code writes both replies from the state. No model call and no search.
        """
        if self.memory is None:
            return self._close(state, render.NOTHING_KEPT)
        preferences = Preferences.model_validate(state.get("preferences") or {})
        if state.get("memory_request") != "forget":
            remembered = state.get("remembered") or {}
            titles = [r["title"] for r in remembered.get("chosen") or []]
            return self._close(state, render.remembered_reply(preferences, remembered), titles)
        try:
            result = await asyncio.to_thread(self.memory.forget, self.user)
            failure = "" if result.status == "saved" else result.reason or "error"
        except Exception as e:  # the store does not raise; a stand-in or a bug might
            log.warning("memory not deleted (error): %s", e)
            failure = "error"
        if failure:
            report = {"status": "failed", "reason": failure, "request": "forget"}
            return {"memory": report, **self._close(state, render.FORGET_FAILED)}
        cleared = preferences.model_copy(
            update={"low_carb": False, "vegetarian": False, "dairy_free": False, "avoid_ingredients": []}
        )
        current = state.get("language") or S.DEFAULT_LANGUAGE
        return {
            "preferences": cleared.model_dump(),
            "remembered": Remembered().model_dump(),
            # Nothing of before the deletion is saved again: the session is recorded anew
            # once it searches or chooses, and the language with the next value that changes.
            "memory_saved": {
                "profile": memory_profile(cleared, current),
                "chosen_id": state.get("chosen_id"),
                "description": None,
                "blocked": "",
            },
            "session_active": False,
            "memory": {"status": "saved", "reason": "", "request": "forget"},
            **self._close(state, render.FORGOTTEN),
        }

    async def _remember(self, state: ConversationState) -> dict[str, Any]:
        """Save what the turn learned about the person, when it differs from what was last saved (D7, D8).

        One transaction, no model call. A failure is reported and changes nothing else:
        the reply was written before this step, and the next turn tries again.
        """
        request = state.get("memory_request") or ""
        if self.memory is None:
            return {"memory": {"status": "off", "reason": "", "request": request}}
        if request == "forget":
            return {}  # the memory step deleted, and reported it
        saved = state.get("memory_saved") or {}
        if saved.get("blocked"):  # the memory could not be read: nothing is saved over it (D13)
            return {"memory": {"status": "failed", "reason": saved["blocked"], "request": request}}

        preferences = Preferences.model_validate(state.get("preferences") or {})
        profile = memory_profile(preferences, state.get("language") or S.DEFAULT_LANGUAGE)
        active = bool(state.get("session_active"))
        description = one_line(preferences.description, S.MEMORY_DESCRIPTION_MAX_CHARS) if active else None
        chosen_id = state.get("chosen_id")
        chosen_now = bool(chosen_id) and (state.get("presented") is not None or chosen_id != saved.get("chosen_id"))
        if profile == saved.get("profile") and description == saved.get("description") and not chosen_now:
            return {"memory": {"status": "unchanged", "reason": "", "request": request}}

        values: dict[str, Any] = dict(profile)
        if chosen_now:
            values["chosen"] = {"id": chosen_id, "title": self._title(state, chosen_id)}
        if active:
            values["session"] = {"session_id": self.session_id, "description": description}
        try:
            result = await asyncio.to_thread(self.memory.save, self.user, values)
            failure = "" if result.status == "saved" else result.reason or "error"
        except Exception as e:  # the store does not raise; a stand-in or a bug might
            log.warning("memory not saved (error): %s", e)
            failure = "error"
        if failure:
            return {"memory": {"status": "failed", "reason": failure, "request": request}}
        update: dict[str, Any] = {
            "memory": {"status": "saved", "reason": "", "request": request},
            "memory_saved": {
                "profile": profile,
                "chosen_id": chosen_id if chosen_now else saved.get("chosen_id"),
                "description": description,
                "blocked": "",
            },
        }
        if result.remembered is not None:  # the state and the file agree
            update["remembered"] = result.remembered.model_dump()
        return update

    @staticmethod
    def _title(state: ConversationState, recipe_id: str) -> str:
        """The title of a recipe the state knows: presented this turn, shown, or chosen earlier."""
        presented = state.get("presented") or {}
        if presented.get("id") == recipe_id and presented.get("title"):
            return presented["title"]
        known = [*state.get("shown", []), *((state.get("remembered") or {}).get("chosen") or [])]
        return next((r["title"] for r in known if r["id"] == recipe_id), recipe_id)

    async def _localize(self, state: ConversationState) -> dict[str, Any]:
        """End the turn: translate a reply that code wrote, then add both messages to the history (D5).

        No model call in English, for a reply the model wrote itself, or after a turn in
        which the model could not be reached.
        """
        reply = state["reply"]
        by_code = bool(state.get("reply_by_code"))
        update: dict[str, Any] = {
            "english_reply": reply if by_code else "",
            "translated": False,
            "translation_calls": 0,
            "english_lines": 0,
        }
        current = state.get("language") or S.DEFAULT_LANGUAGE
        if by_code and current != S.DEFAULT_LANGUAGE and state.get("action") != "error":
            result = await language.translate(
                self.translator, reply, current, state.get("keep") or [], state.get("written") or []
            )
            reply = result.text
            update.update(
                translated=result.translated, translation_calls=result.calls, english_lines=result.english_lines
            )
        return {
            **update,
            "reply": reply,
            "messages": [
                {"role": "user", "content": state["user_message"]},
                {"role": "assistant", "content": reply},  # what the person read (D10)
            ],
        }

    # ------------------------------------------------------------------ use

    def _begin(self) -> dict[str, Any]:
        """Read the person's memory, once, and work out what the session starts from (D6).

        The remembered restrictions and ingredients become preferences of the session,
        and the remembered language its conversation language. A memory that cannot be
        read gives the start of a new person, and a session that saves nothing over it.
        """
        if self._seed is not None:
            return self._seed
        if self.memory is None:
            self._seed = {}
            return self._seed
        with tracing.record("span", "read-memory", input=self.user) as rec:
            try:
                remembered = self.memory.read(self.user)
            except Exception as e:  # the store does not raise; a stand-in or a bug might
                log.warning("memory not read (error): %s", e)
                remembered = Remembered(reason="error")
            if rec is not None:
                rec.put(
                    restrictions=len(remembered.restrictions),
                    avoid_ingredients=len(remembered.avoid_ingredients),
                    chosen=len(remembered.chosen),
                    sessions=len(remembered.sessions),
                    language=remembered.language or "",
                )
                if remembered.reason:
                    rec.fail(remembered.reason)
        preferences = Preferences(
            low_carb=remembered.low_carb,
            vegetarian=remembered.vegetarian,
            dairy_free=remembered.dairy_free,
            avoid_ingredients=remembered.avoid_ingredients,
        )
        self._seed = {
            "session_id": self.session_id,
            "preferences": preferences.model_dump(),
            "language": language.language_code(remembered.language) or S.DEFAULT_LANGUAGE,
            "remembered": remembered.model_dump(),
            "memory_saved": {
                "profile": memory_profile(preferences, remembered.language),
                "chosen_id": None,
                "description": None,
                "blocked": remembered.reason,
            },
            "session_active": False,
        }
        return self._seed

    async def start(self) -> Welcome:
        """What the assistant says before the first message: a welcome for a returning person, or the greeting (D11).

        Code writes the welcome from the memory. In another language than English it is
        translated and checked like any reply code wrote. Calling this is optional, and
        calling it again gives the same text with no further model call.
        """
        if self._welcome is not None:
            return self._welcome
        if self.memory is None:  # nothing is read and no model is called: no trace of the start (add-tracing D1)
            seed = self._begin()
            self._welcome = Welcome(render.GREETING, returning=False, language=seed.get("language") or S.DEFAULT_LANGUAGE)
            return self._welcome
        with self.tracer.turn("session-start", self._labels()) as root:
            welcome = await self._welcome_text()
            root.put(
                output=welcome.text,
                returning=welcome.returning,
                language=welcome.language,
                english_lines=welcome.english_lines,
            )
        self._welcome = Welcome(
            welcome.text,
            returning=welcome.returning,
            language=welcome.language,
            translated=welcome.translated,
            translation_calls=welcome.translation_calls,
            english_lines=welcome.english_lines,
            english_text=welcome.english_text,
            usage=root.usage(),
            trace=self.tracer.report(root),
        )
        return self._welcome

    async def _welcome_text(self) -> Welcome:
        seed = self._begin()
        remembered = Remembered.model_validate(seed.get("remembered") or {})
        current = seed.get("language") or S.DEFAULT_LANGUAGE
        if not remembered.has_something:
            return Welcome(render.GREETING, returning=False, language=current)
        text = render.welcome(remembered.model_dump())
        translated, calls, english, in_english = text, 0, text, 0
        if current != S.DEFAULT_LANGUAGE:
            result = await language.translate(self.translator, text, current, [r.title for r in remembered.chosen])
            translated, calls, in_english = result.text, result.calls, result.english_lines
        return Welcome(
            translated,
            returning=True,
            language=current,
            translated=translated != english,
            translation_calls=calls,
            english_lines=in_english,
            english_text=english,
        )

    def _labels(self) -> TraceLabels:
        """The session, and the person when the conversation has a memory (add-tracing D8)."""
        return TraceLabels(session_id=self.session_id, user=self.user if self.memory is not None else None)

    async def send(self, text: str) -> Turn:
        """Handle one message from the person and return the reply.

        The turn is recorded as one trace; the turn reports what it used, traced or not (add-tracing D1, D7).
        """
        with self.tracer.turn("turn", self._labels(), input=text) as root:
            values = await self._turn(text)
            root.put(
                output=values["reply"],
                action=values["action"],
                language=values.get("language") or S.DEFAULT_LANGUAGE,
                image_status=(values.get("image") or {}).get("status", "none"),
                memory_status=(values.get("memory") or {}).get("status", "off"),
                english_lines=values.get("english_lines") or 0,
            )
        return Turn(
            reply=values["reply"],
            action=values["action"],
            model_calls=values["model_calls"],
            search_runs=values["search_runs"],
            brief=SearchBrief.model_validate(values["brief"]) if values.get("brief") else None,
            result=SearchResult.model_validate(values["result"]) if values.get("result") else None,
            compared=tuple(values.get("compared") or ()),
            aspect=values.get("aspect") or "",
            language=values.get("language") or S.DEFAULT_LANGUAGE,
            translated=bool(values.get("translated")),
            translation_calls=values.get("translation_calls") or 0,
            english_lines=values.get("english_lines") or 0,
            english_reply=values.get("english_reply") or "",
            image=ImageResult.model_validate(values["image"]) if values.get("image") else None,
            memory=MemoryReport(**values["memory"]) if values.get("memory") else MemoryReport(),
            usage=root.usage(),
            trace=self.tracer.report(root),
            record=root,
        )

    async def _turn(self, text: str) -> dict[str, Any]:
        snapshot = await self.graph.aget_state(self.config)
        first = {} if snapshot.values else self._begin()  # the first message carries what is remembered
        turn_input = {
            **first,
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
            "reply_by_code": False,
            "keep": [],
            "written": [],
            "english_reply": "",
            "translated": False,
            "translation_calls": 0,
            "english_lines": 0,
            "recipes_asked": None,
            "presented": None,
            "image": None,
            "memory_request": "",
            "memory": None,
        }
        return await self.graph.ainvoke(turn_input, self.config)

    async def state(self) -> dict[str, Any]:
        """The conversation state: messages, preferences, recipes shown, the recipe chosen and the language."""
        snapshot = await self.graph.aget_state(self.config)
        return {**new_state(), **(self._begin() if not snapshot.values else {}), **snapshot.values}
