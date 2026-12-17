"""Live checks: the real models through OpenRouter, on the real catalog (design D16; tasks 13.x).

These spend credit. They run only with `pytest --live -m live` and an API key in
the environment or in `.env`; otherwise every test here is skipped.
"""

import logging
import re

import pytest

from tastyai.agents.llm import make_models
from tastyai.agents.orchestrator import Conversation
from tastyai.agents import render
from tastyai.agents.records import Preferences, RecommendedRecipe, SearchBrief, SearchResult
from tastyai.agents.search_agent import SearchAgent
from tastyai.agents.tools import open_recipe_tools
from tests.scripted import run

pytestmark = pytest.mark.live

USAGE = re.compile(r"model call (\S+): model=(\S+) input_tokens=(\d+) output_tokens=(\d+)")


@pytest.fixture
def usage(caplog, request):
    """Print the model calls and tokens a test used (task 13.4)."""
    with caplog.at_level(logging.INFO, logger="tastyai.agents"):
        yield
    # At teardown `caplog.messages` is already empty: read the records of the test itself.
    messages = [record.getMessage() for record in caplog.get_records("call")]
    calls = [m.groups() for m in map(USAGE.search, messages) if m]
    by_label: dict[str, list[int]] = {}
    for label, _, tokens_in, tokens_out in calls:
        entry = by_label.setdefault(label, [0, 0, 0])
        entry[0] += 1
        entry[1] += int(tokens_in)
        entry[2] += int(tokens_out)
    total_in, total_out = sum(e[1] for e in by_label.values()), sum(e[2] for e in by_label.values())
    print(f"\n[usage] {request.node.name}: {len(calls)} model calls, {total_in} input tokens, {total_out} output tokens")
    for label, (count, tokens_in, tokens_out) in sorted(by_label.items()):
        print(f"[usage]   {label}: {count} calls, {tokens_in} in, {tokens_out} out")
    print(f"[usage]   models: {sorted({model for _, model, _, _ in calls})}")


class NoSearch:
    """For tests of understanding alone: records that a search was asked for and finds nothing."""

    def __init__(self):
        self.briefs = []

    async def __call__(self, brief):
        self.briefs.append(brief)
        return SearchResult(outcome="nothing_found")


class NoTools:
    async def get_recipe(self, recipe_id):
        return None


def one_message(text):
    """Send one message to a fresh conversation, with the search replaced by a stand-in."""
    search = NoSearch()

    async def go():
        conversation = Conversation(make_models().orchestrator, search, NoTools())
        turn = await conversation.send(text)
        return turn, await conversation.state()

    turn, state = run(go())
    return turn, state, search


# ---------------------------------------------------------------- 13.1 the search agent on the demo request


@pytest.mark.full_data
@pytest.mark.slow
def test_low_carb_italian_dinner_in_30_minutes(full_paths, usage):
    brief = SearchBrief(description="low-carb Italian dinner", low_carb=True, max_total_minutes=30)

    async def go():
        async with open_recipe_tools(full_paths) as tools:
            agent = await SearchAgent.create(make_models().search, tools)
            return await agent.run(brief)

    result = run(go())
    print(f"\n[result] outcome={result.outcome} steps={result.steps} tool_calls={result.tool_calls}")
    for recipe in result.recipes:
        print(f"[result]   {recipe.id} {recipe.title} - {recipe.total_minutes} min, {recipe.carbs_g} g carbs: {recipe.reason}")
    assert len(result.recipes) == 3
    assert all(r.total_minutes <= 30 and r.low_carb for r in result.recipes)
    assert result.loosened == [] and result.outcome == "found"


# ---------------------------------------------------------------- 13.2 the demo conversation


@pytest.mark.full_data
@pytest.mark.slow
def test_request_refinement_and_choice(full_paths, usage):
    async def go():
        models = make_models()
        async with open_recipe_tools(full_paths) as tools:
            agent = await SearchAgent.create(models.search, tools)
            conversation = Conversation(models.orchestrator, agent.run, tools)
            first = await conversation.send("Hi, I'm looking for a low-carb Italian dinner.")
            after_first = await conversation.state()
            second = await conversation.send(
                "These look good, but I don't have much time. Do you have something quicker?"
            )
            after_second = await conversation.state()
            third = await conversation.send("I'll take the first one.")
            return first, second, third, after_first, after_second, await conversation.state()

    first, second, third, after_first, after_second, final = run(go())
    for number, turn in enumerate((first, second, third), start=1):
        print(f"\n[turn {number}] action={turn.action} model_calls={turn.model_calls} search_runs={turn.search_runs}")
        print(turn.reply)

    assert first.action == "search" and 2 <= len(first.result.recipes) <= 3
    assert all(r.low_carb for r in first.result.recipes)
    known_first = [r["total_minutes"] for r in after_first["shown"] if r["time_known"]]

    assert second.action == "search" and second.result.recipes
    # Scenario "Something quicker with the real models": no quicker option has an unknown time.
    assert all(r.time_known and r.total_minutes is not None for r in second.result.recipes)
    assert "time not stated" not in second.reply
    assert second.brief.max_total_minutes is not None
    if not second.result.loosened:
        assert all(r.total_minutes <= second.brief.max_total_minutes for r in second.result.recipes)
    if known_first:
        assert min(r.total_minutes for r in second.result.recipes) < min(known_first)  # something quicker
    assert second.brief.low_carb is True  # the earlier preference still applies
    assert not {r.id for r in second.result.recipes} & {r["id"] for r in after_first["shown"]}

    assert third.action == "present"
    assert final["chosen_id"] == after_second["last_suggested"][0]
    assert "Ingredients:" in third.reply and "Directions:" in third.reply
    for turn in (first, second, third):
        assert turn.model_calls <= 3 and turn.search_runs <= 1


# ---------------------------------------------------------------- 13.3 understanding, with the real model


def test_several_preferences_in_one_message_live(usage):
    turn, state, search = one_message("something Italian and low-carb for tonight, I have 30 minutes")
    preferences = Preferences.model_validate(state["preferences"])
    print(f"\n[understood] action={turn.action} preferences={preferences.model_dump()}")
    assert preferences.low_carb is True and preferences.max_total_minutes == 30
    assert "italian" in preferences.description.lower() and "dinner" in preferences.description.lower()
    assert turn.action == "search" and len(search.briefs) == 1


def test_greeting_live(usage):
    turn, _, search = one_message("hello")
    print(f"\n[reply] action={turn.action}: {turn.reply}")
    assert search.briefs == [] and turn.action == "answer" and turn.reply


def test_request_too_vague_to_search_live(usage):
    turn, _, search = one_message("I'm hungry")
    print(f"\n[reply] action={turn.action}: {turn.reply}")
    assert search.briefs == [] and turn.action == "ask"
    assert turn.reply.count("?") == 1  # one question


def test_unrelated_request_live(usage):
    turn, _, search = one_message("write me a cover letter")
    print(f"\n[reply] action={turn.action}: {turn.reply}")
    assert search.briefs == [] and turn.action == "decline"
    assert re.search(r"meal|recipe|food|cook|eat", turn.reply.lower())


# ---------------------------------------------------------------- add-recipe-comparison 8.x


def turn_usage(caplog, start):
    """Model calls and tokens logged since record number `start` (task 8.4)."""
    calls = [m.groups() for m in map(USAGE.search, (r.getMessage() for r in caplog.records[start:])) if m]
    labels = ", ".join(f"{label} {tokens_in} in / {tokens_out} out" for label, _, tokens_in, tokens_out in calls)
    total_in, total_out = sum(int(c[2]) for c in calls), sum(int(c[3]) for c in calls)
    return f"{len(calls)} model calls, {total_in} input tokens, {total_out} output tokens ({labels})"


class ListedSearch:
    """Stands in for the search agent: the first recipes of one real tool search, then nothing.

    The live checks of understanding need recipes on the table, not a search agent run.
    """

    def __init__(self, tools):
        self.tools, self.briefs = tools, []

    async def __call__(self, brief):
        self.briefs.append(brief)
        if len(self.briefs) > 1:
            return SearchResult(outcome="nothing_found")
        found = await self.tools.call("search_recipes", {"query": "low-carb Italian dinner", "low_carb": True, "limit": 3})
        recipes = [RecommendedRecipe.model_validate({**r, "reason": "A low-carb Italian dinner."}) for r in found.data["recipes"]]
        return SearchResult(outcome="found", recipes=recipes, steps=1, tool_calls=1)


def after_suggestions(full_paths, caplog, follow_up):
    """Show three recipes, then send the follow-up with the real model. Returns the turn, the state before it and the search."""

    async def go():
        async with open_recipe_tools(full_paths) as tools:
            search = ListedSearch(tools)
            conversation = Conversation(make_models().orchestrator, search, tools)
            await conversation.send("Hi, I'm looking for a low-carb Italian dinner.")
            before = await conversation.state()
            start = len(caplog.records)
            turn = await conversation.send(follow_up)
            print(f"\n[follow-up] {turn_usage(caplog, start)}")
            return turn, before, search

    turn, before, search = run(go())
    print(f"[follow-up] action={turn.action} aspect={turn.aspect!r} compared={turn.compared}")
    print(turn.reply)
    return turn, before, search


@pytest.mark.full_data
@pytest.mark.slow
def test_comparison_in_the_conversation(full_paths, usage, caplog):
    """The assignment's own comparison question, after a real search by the real search agent."""

    async def go():
        models = make_models()
        async with open_recipe_tools(full_paths) as tools:
            agent = await SearchAgent.create(models.search, tools)
            conversation = Conversation(models.orchestrator, agent.run, tools)
            first = await conversation.send("Hi, I'm looking for a low-carb Italian dinner.")
            before = await conversation.state()
            start = len(caplog.records)
            second = await conversation.send("How does the prep time of the first option compare to the second?")
            print(f"\n[comparison turn] {turn_usage(caplog, start)}")
            catalog = [await tools.get_recipe(i) for i in before["last_suggested"][:2]]
            return first, second, before, await conversation.state(), catalog

    first, second, before, after, catalog = run(go())
    print(f"[comparison turn] action={second.action} aspect={second.aspect!r} model_calls={second.model_calls}")
    print(first.reply, second.reply, sep="\n\n")

    assert first.action == "search" and len(before["last_suggested"]) >= 2
    assert second.action == "compare" and second.search_runs == 0  # no search is run
    assert second.compared == tuple(before["last_suggested"][:2])  # the first and the second
    for record in catalog:  # the total time of both, equal to the values in the catalog
        time = f"{record['total_minutes']} min" if record["time_known"] else "time not stated"
        assert f"- {record['title']}: {time}" in second.reply
    if all(record["time_known"] for record in catalog):
        assert "faster than" in second.reply or "take the same time" in second.reply  # which one is faster
    else:  # a time the catalog does not know is never compared
        assert "nothing to compare" in second.reply and "faster than" not in second.reply
    assert second.aspect in ("prep_time", "time")
    if second.aspect == "prep_time":
        assert render.PREP_TIME_NOTE in second.reply
    assert second.model_calls <= 2
    for key in ("preferences", "shown", "last_suggested", "chosen_id"):
        assert after[key] == before[key], key


@pytest.mark.full_data
@pytest.mark.slow
def test_question_about_recipes_already_shown_live(full_paths, usage, caplog):
    turn, before, search = after_suggestions(full_paths, caplog, "Which of these is the quickest?")
    assert turn.action == "compare" and turn.aspect == "time"
    assert set(turn.compared) == set(before["last_suggested"]) and len(turn.compared) == 3
    assert len(search.briefs) == 1 and turn.search_runs == 0  # no search for the follow-up
    assert turn.model_calls <= 2


@pytest.mark.full_data
@pytest.mark.slow
def test_asking_for_a_different_option_live(full_paths, usage, caplog):
    turn, before, search = after_suggestions(
        full_paths, caplog, "That sounds good, but do you have an option with less carbs?"
    )
    assert turn.action == "search" and turn.compared == ()  # a search, not a comparison
    assert len(search.briefs) == 2
    lowest_shown = min(r["carbs_g"] for r in before["shown"] if r["nutrition_known"])
    assert search.briefs[1].max_carbs_g is not None and search.briefs[1].max_carbs_g < lowest_shown
