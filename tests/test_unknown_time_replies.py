"""Change fix-unreliable-total-time, group 8: replies and comparisons when a recipe's time is unknown.

The model is scripted. The conversation tests use the real recipe tools on the small
index, which holds two hand-written recipes with unknown time.
"""

import re

import pytest

from tastyai.agents import prompts, render
from tastyai.agents.comparison import comparison_text, single_text
from tastyai.agents.orchestrator import Conversation, state_summary
from tastyai.agents.records import RecommendedRecipe
from tastyai.agents.search_agent import SearchAgent
from tastyai.data import settings as S
from tastyai.recipes_mcp.models import compare as tool_compare
from tests.conftest import MCP_ROWS, QUICK_ID, SLOW_ID, TIMELESS_ID, TIMELESS_ROWS, TIMELESS_TOO_ID
from tests.scripted import call, compare, latest, reply_text, scripted, submit, submit_found, understand
from tests.test_orchestrator import found
from tests.test_orchestrator_compare import CLOSING, OPENING, converse, sentences, suggest

QUICK, SLOW, UNKNOWN, TIE = MCP_ROWS  # 20 min, 45 min, 30 min without nutrition, 20 min
TIMELESS, TIMELESS_TOO = TIMELESS_ROWS  # time unknown; 640 kcal / 55 g and 700 kcal / 70 g
MINUTES = re.compile(r"\d+\s*min")
slow = pytest.mark.slow


def compared(*rows):
    """What the compare tool returns for these catalog rows."""
    return tool_compare(rows).model_dump()


# ================================================================ no index needed

# ---------------------------------------------------------------- 8.1, 8.2 suggestions and the full recipe


def test_a_suggestion_line_with_unknown_time():
    recipe = RecommendedRecipe.model_validate({**TIMELESS, "reason": "Rich and slow."})
    line = render.suggestion_line(2, recipe)
    assert line == f"2. {TIMELESS['title']} - time not stated, 640 kcal and 55 g carbs per serving. Rich and slow."
    assert not MINUTES.search(line)
    known = render.suggestion_line(1, RecommendedRecipe.model_validate({**QUICK, "reason": "Quick."}))
    assert f"{QUICK['title']} - 20 min, " in known


def test_time_short_never_gives_a_number_for_unknown_time():
    assert render.time_short(True, 20) == "20 min"
    assert render.time_short(False, None) == render.time_short(False, 13) == render.time_short(True, None)
    assert render.time_short(False, 13) == "time not stated"


def test_the_full_recipe_with_unknown_time():
    text = render.full_recipe(TIMELESS)
    assert "Total time: not stated in the recipe" in text.splitlines()
    assert not MINUTES.search(text.split("Ingredients:")[0])
    assert "Total time: 20 min" in render.full_recipe(QUICK).splitlines()


# ---------------------------------------------------------------- 8.3 to 8.6 the comparison text


def test_comparing_time_when_one_is_unknown():
    text = comparison_text(compared(SLOW, TIMELESS, QUICK), "time")
    assert text.splitlines() == [
        "Total time:",
        f"- {SLOW['title']}: 45 min",
        f"- {TIMELESS['title']}: time not stated",
        f"- {QUICK['title']}: 20 min",
        f"{QUICK['title']} is 25 min faster than {SLOW['title']}.",
    ]


def test_comparing_time_when_none_is_known():
    text = comparison_text(compared(TIMELESS, TIMELESS_TOO), "time")
    assert text.splitlines() == [
        "Total time:",
        f"- {TIMELESS['title']}: time not stated",
        f"- {TIMELESS_TOO['title']}: time not stated",
        "The time is not stated for either of these recipes, so there is nothing to compare.",
    ]
    assert "faster" not in text and not MINUTES.search(text)
    three = comparison_text(compared(TIMELESS, TIMELESS_TOO, {**TIMELESS, "id": "rnlg-1"}), "time")
    assert "The time is not stated for any of these recipes" in three


def test_comparing_time_when_only_one_is_known():
    text = comparison_text(compared(TIMELESS, SLOW), "time")
    assert text.splitlines()[1:] == [
        f"- {TIMELESS['title']}: time not stated",
        f"- {SLOW['title']}: 45 min",
        f"Only {SLOW['title']} states its time, so there is nothing to compare it with.",
    ]
    assert "faster" not in text


def test_preparation_time_when_one_is_unknown():
    text = comparison_text(compared(QUICK, TIMELESS, SLOW), "prep_time")
    assert f"- {TIMELESS['title']}: time not stated" in text and text.endswith(render.PREP_TIME_NOTE)


def test_asking_for_the_time_of_one_recipe():
    assert single_text(TIMELESS, "time") == f"The time of {TIMELESS['title']} is not stated in the recipe."
    assert not MINUTES.search(single_text(TIMELESS, "prep_time"))
    assert single_text(QUICK, "time") == f"{QUICK['title']} takes 20 min in total."


def test_all_values_with_unknown_time():
    """Task 8.6: the time is "not stated", and the nutrition is still compared."""
    lines = comparison_text(compared(TIMELESS, QUICK), "all").splitlines()
    assert lines[0] == (
        f"- {TIMELESS['title']}: time not stated, 4 servings, 640 kcal, 30 g protein, "
        "55 g carbohydrates and 12 g fat per serving"
    )
    assert lines[1].startswith(f"- {QUICK['title']}: 20 min, 4 servings, 310 kcal")
    assert f"Only {QUICK['title']} states its time, so there is nothing to compare it with." in lines
    assert f"{QUICK['title']} has 330 kcal less per serving than {TIMELESS['title']}." in lines
    assert f"{QUICK['title']} has 46 g fewer carbohydrates per serving than {TIMELESS['title']}." in lines
    one = single_text(TIMELESS, "all")
    assert one.startswith(f"{TIMELESS['title']}: time not stated, 4 servings, 640 kcal")


# ---------------------------------------------------------------- 8.7 what the model sees


def test_the_model_sees_time_unknown_and_no_number():
    state = {"shown": [QUICK, TIMELESS, SLOW], "last_suggested": [QUICK_ID, TIMELESS_ID], "preferences": {}}
    lines = state_summary(state).splitlines()
    assert f"1. id {QUICK_ID}: {QUICK['title']} - 20 min, 310.0 kcal, 9.0 g carbs per serving" in lines
    assert f"2. id {TIMELESS_ID}: {TIMELESS['title']} - time unknown, 640.0 kcal, 55.0 g carbs per serving" in lines
    assert f"- id {SLOW_ID}: {SLOW['title']} - 45 min, 520.0 kcal, 60.0 g carbs per serving" in lines


def test_the_prompts_say_what_to_do_with_unknown_time():
    assert S.QUICKER_DEFAULT_MAX_MINUTES == 30
    assert 'A recipe listed with "time unknown" has no time to go by: skip it.' in prompts.ORCHESTRATOR_SYSTEM
    assert "has a known time, set max_total_minutes to 30." in prompts.ORCHESTRATOR_SYSTEM
    assert "__" not in prompts.ORCHESTRATOR_SYSTEM
    assert "A recipe with time_known false has no total time. It never meets a time limit" in prompts.SEARCH_AGENT_SYSTEM


# ================================================================ the conversation, with the real recipe tools


@slow
def test_a_suggestion_with_unknown_time(with_recipe_tools):
    turns, states, _ = converse(with_recipe_tools, scripted(*suggest()), ["an italian dinner"], found(QUICK, TIMELESS))
    reply = turns[0].reply
    line = next(l for l in reply.splitlines() if TIMELESS["title"] in l)
    assert line.startswith(f"2. {TIMELESS['title']} - time not stated, 640 kcal and 55 g carbs per serving.")
    assert not MINUTES.search(line)
    assert f"1. {QUICK['title']} - 20 min, " in reply
    shown = {r["id"]: r for r in states[0]["shown"]}
    assert shown[TIMELESS_ID]["time_known"] is False and shown[TIMELESS_ID]["total_minutes"] is None


@slow
def test_the_person_chooses_a_recipe_with_unknown_time(with_recipe_tools):
    model = scripted(*suggest(), understand("present", chosen_id=TIMELESS_ID, description="italian dinner"))
    turns, states, _ = converse(
        with_recipe_tools, model, ["an italian dinner", "the second one"], found(QUICK, TIMELESS)
    )
    full = turns[1].reply
    assert full.splitlines()[0] == TIMELESS["title"]
    assert "Total time: not stated in the recipe" in full.splitlines()
    assert not MINUTES.search(full.split("Ingredients:")[0])
    assert all(f"- {ingredient}" in full for ingredient in TIMELESS["ingredients"])
    assert states[1]["chosen_id"] == TIMELESS_ID and turns[1].tool_calls == 1


@slow
def test_which_is_the_quickest_when_one_time_is_unknown(with_recipe_tools):
    model = scripted(*suggest(), lambda messages: compare(latest(messages), "time"), sentences())
    turns, _, search = converse(
        with_recipe_tools,
        model,
        ["an italian dinner", "which of these is the quickest?"],
        found(SLOW, TIMELESS, QUICK),
    )
    second = turns[1]
    assert second.reply == "\n\n".join(
        [
            OPENING,
            f"Total time:\n- {SLOW['title']}: 45 min\n- {TIMELESS['title']}: time not stated\n"
            f"- {QUICK['title']}: 20 min\n{QUICK['title']} is 25 min faster than {SLOW['title']}.",
            CLOSING,
        ]
    )
    assert second.compared == (SLOW_ID, TIMELESS_ID, QUICK_ID) and second.tool_calls == 1
    assert second.search_runs == 0 and len(search.briefs) == 1


@slow
def test_which_is_quicker_when_no_time_is_known(with_recipe_tools):
    model = scripted(*suggest(), compare([TIMELESS_ID, TIMELESS_TOO_ID], "time"), sentences())
    turns, _, _ = converse(
        with_recipe_tools, model, ["a beef ragu", "which of the two is quicker?"], found(TIMELESS, TIMELESS_TOO)
    )
    body = turns[1].reply.split("\n\n")[1]
    assert body == (
        f"Total time:\n- {TIMELESS['title']}: time not stated\n- {TIMELESS_TOO['title']}: time not stated\n"
        "The time is not stated for either of these recipes, so there is nothing to compare."
    )
    assert "faster" not in turns[1].reply and not MINUTES.search(turns[1].reply)
    assert turns[1].tool_calls == 1  # the compare tool answered, with no fastest recipe


@slow
def test_how_long_does_a_recipe_with_unknown_time_take(with_recipe_tools):
    model = scripted(*suggest(), compare([TIMELESS_ID], "time"), sentences())
    turns, _, _ = converse(
        with_recipe_tools, model, ["an italian dinner", "how long does the second one take?"], found(QUICK, TIMELESS)
    )
    assert turns[1].reply.split("\n\n")[1] == f"The time of {TIMELESS['title']} is not stated in the recipe."
    assert turns[1].compared == (TIMELESS_ID,) and turns[1].tool_calls == 1


# ---------------------------------------------------------------- 8.8, 8.9 something quicker, both agents and the real tools


def _quicker(with_recipe_tools, first_search, first_submit, limit):
    """Two turns with the real search agent: suggestions, then "something quicker" with a time limit."""
    seen = {}

    def second_understanding(messages):
        seen["instructions"] = messages[0].content
        return understand("search", description="italian dinner", max_total_minutes=limit)

    orchestrator_model = scripted(
        understand("search", description="italian dinner"), reply_text(), second_understanding, reply_text()
    )
    search_model = scripted(
        call("search_recipes", **first_search),
        first_submit,
        call("search_recipes", query="italian dinner", max_total_minutes=limit, limit=25),
        submit_found(3),
    )

    async def go(tools):
        agent = await SearchAgent.create(search_model, tools)
        conversation = Conversation(orchestrator_model, agent.run, tools)
        return await conversation.send("an italian dinner"), await conversation.send("something quicker?")

    first, second = with_recipe_tools(go)
    return first, second, seen["instructions"]


@slow
def test_something_quicker(with_recipe_tools):
    """Scenario "Something quicker": every recipe in the new list has a known time at or under the limit."""
    first, second, instructions = _quicker(
        with_recipe_tools,
        {"query": "italian dinner", "limit": 25},
        submit((SLOW_ID, "A classic."), (TIMELESS_ID, "Rich and slow.")),
        limit=40,  # 5 minutes less than the 45-minute recipe, the only one with a known time
    )
    assert [r.id for r in first.result.recipes] == [SLOW_ID, TIMELESS_ID]
    assert f"1. id {SLOW_ID}: {SLOW['title']} - 45 min" in instructions
    assert f"2. id {TIMELESS_ID}: {TIMELESS['title']} - time unknown" in instructions
    assert second.brief.max_total_minutes == 40 and second.result.outcome == "found"
    assert second.result.recipes and second.result.loosened == []
    assert all(r.time_known and r.total_minutes <= 40 for r in second.result.recipes)
    assert "time not stated" not in second.reply
    assert not {SLOW_ID, TIMELESS_ID} & {r.id for r in second.result.recipes}  # recipes shown are left out


@slow
def test_something_quicker_after_suggestions_with_unknown_time(with_recipe_tools):
    """Scenario: none of the latest suggestions has a known time; the search still runs with a time limit."""
    first, second, instructions = _quicker(
        with_recipe_tools,
        {"query": "beef ragu", "limit": 10},
        submit((TIMELESS_ID, "Rich and slow."), (TIMELESS_TOO_ID, "Baked.")),
        limit=S.QUICKER_DEFAULT_MAX_MINUTES,
    )
    assert [(r.id, r.time_known) for r in first.result.recipes] == [(TIMELESS_ID, False), (TIMELESS_TOO_ID, False)]
    assert first.reply.count("time not stated") == 2
    latest_lines = instructions.split("Latest suggestions, in the order shown:")[1].split("Recipe chosen")[0]
    assert latest_lines.count("time unknown") == 2 and not MINUTES.search(latest_lines)
    assert second.search_runs == 1 and second.brief.max_total_minutes == 30
    assert second.result.outcome == "found" and second.result.recipes
    assert all(r.time_known and r.total_minutes <= 30 for r in second.result.recipes)
    assert "time not stated" not in second.reply
