"""Live checks: the real models through OpenRouter, on the real catalog (design D16; tasks 13.x).

These spend credit. They run only with `pytest --live -m live` and an API key in
the environment or in `.env`; otherwise every test here is skipped.
"""

import logging
import re

import pytest

from tastyai.agents.llm import make_models
from tastyai.agents.orchestrator import Conversation
from tastyai.agents.records import Preferences, SearchBrief, SearchResult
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
    fastest_first = min(r["total_minutes"] for r in after_first["shown"])

    assert second.action == "search" and second.result.recipes
    assert min(r.total_minutes for r in second.result.recipes) < fastest_first  # something quicker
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
