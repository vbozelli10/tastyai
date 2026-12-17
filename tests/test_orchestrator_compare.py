"""Comparison questions in the conversation (spec conversation-orchestrator; add-recipe-comparison tasks 1.3, 3.x to 7.x).

The model is scripted and the search agent is a stand-in, as in test_orchestrator.py.
The recipe tools are real: the recipes MCP server on the small index, so every
value in a reply went through `compare_recipes` or `get_recipe`.
"""

import polars as pl
import pytest

from tastyai.agents import prompts, render
from tastyai.agents.orchestrator import Conversation
from tastyai.agents.records import Preferences
from tastyai.agents.tools import ToolsUnavailable
from tastyai.data import settings as S
from tests.conftest import MCP_ROWS, QUICK_ID, SLOW_ID, TIE_ID, UNKNOWN_ID
from tests.scripted import by_title, compare, latest, reply_text, scripted, text, understand
from tests.test_orchestrator import NOTHING, StubSearch, found

pytestmark = pytest.mark.slow  # the small index loads the embedding model

QUICK, SLOW, UNKNOWN, TIE = MCP_ROWS  # 20 min / 310 kcal / 9 g, 45 / 520 / 60, 30 / unknown, the same as QUICK
OPENING, CLOSING = "Here is how they compare.", "Would you like one of them?"
KEPT = ("preferences", "shown", "last_suggested", "chosen_id")


def sentences():
    return reply_text(OPENING, CLOSING)


def suggest(**preferences):
    """The two model replies of a search turn."""
    return [understand("search", **{"description": "italian dinner", **preferences}), reply_text()]


@pytest.fixture(scope="module")
def others(small_index):
    """Two recipes of the small index that are not hand-written: one with nutrition unlike the others, one without."""
    rows = pl.read_parquet(small_index["main"].catalog).head(120).to_dicts()
    known = next(
        r for r in rows
        if r["nutrition_known"] and r["carbs_g"] not in (9.0, 60.0) and r["kcal"] not in (310.0, 520.0)
        and r["time_known"] and r["total_minutes"] not in (20, 45)
    )  # fmt: skip
    unknown = next((r for r in rows if not r["nutrition_known"]), None)
    return {"known": known, "unknown": unknown}


def converse(with_recipe_tools, model, messages, *results, tools=None, events=None):
    """Send the messages in one session, with the real recipe tools unless others are given."""
    search = StubSearch(*results)

    async def go(real_tools):
        used = tools or real_tools
        conversation = Conversation(model, search, used, on_event=events.append if events is not None else None)
        turns, states = [], []
        for message in messages:
            before = getattr(used, "calls", 0)
            turn = await conversation.send(message)
            turn.tool_calls = getattr(used, "calls", 0) - before  # recipe tool calls made in this turn
            turns.append(turn)
            states.append(await conversation.state())
        return turns, states

    turns, states = with_recipe_tools(go)
    return turns, states, search


class BrokenTools:
    """Recipe tools that cannot be reached, or that answer every call with an error."""

    def __init__(self, reachable):
        self.reachable, self.calls = reachable, 0

    async def _fail(self, *_):
        self.calls += 1
        if not self.reachable:
            raise ToolsUnavailable("the server is gone")
        return None

    compare = get_recipe = _fail


# ---------------------------------------------------------------- 1.3 the compare call


def test_the_compare_method_returns_both_recipes(with_recipe_tools):
    async def go(tools):
        return await tools.compare([QUICK_ID, SLOW_ID]), await tools.compare([QUICK_ID, "rnlg-31337"]), tools.calls

    result, unknown_id, calls = with_recipe_tools(go)
    assert [(r["id"], r["total_minutes"]) for r in result["recipes"]] == [(QUICK_ID, 20), (SLOW_ID, 45)]
    assert result["fastest_id"] == QUICK_ID
    assert unknown_id is None and calls == 2  # a tool error is not a comparison


# ---------------------------------------------------------------- 4.1, 5.1 a comparison question


def test_total_time_of_two_recipes(with_recipe_tools):
    model = scripted(*suggest(), compare([QUICK_ID, SLOW_ID], "time"), sentences())
    turns, _, search = converse(
        with_recipe_tools,
        model,
        ["an italian dinner", "how does the time of the first compare to the second?"],
        found(QUICK, SLOW),
    )
    second = turns[1]
    assert second.reply == "\n\n".join(
        [
            OPENING,
            f"Total time:\n- {QUICK['title']}: 20 min\n- {SLOW['title']}: 45 min\n"
            f"{QUICK['title']} is 25 min faster than {SLOW['title']}.",
            CLOSING,
        ]
    )
    assert second.action == "compare" and second.compared == (QUICK_ID, SLOW_ID) and second.aspect == "time"
    assert second.search_runs == 0 and len(search.briefs) == 1  # only the first message searched
    assert second.tool_calls == 1


def test_question_about_recipes_already_shown(with_recipe_tools):
    """ "which of these is the quickest?": every recipe of the latest suggestions, and no search."""
    model = scripted(*suggest(), lambda messages: compare(latest(messages), "time"), sentences())
    turns, _, search = converse(
        with_recipe_tools, model, ["an italian dinner", "which of these is the quickest?"], found(SLOW, UNKNOWN, QUICK)
    )
    assert turns[1].action == "compare" and turns[1].compared == (SLOW_ID, UNKNOWN_ID, QUICK_ID)
    assert f"{QUICK['title']} is the fastest: it is 10 min faster than the next one, {UNKNOWN['title']}." in turns[1].reply
    assert turns[1].search_runs == 0 and len(search.briefs) == 1


# ---------------------------------------------------------------- 4.2 to 4.7 what the reply gives


def test_carbohydrates_across_all_suggestions(with_recipe_tools, others):
    third = others["known"]
    model = scripted(*suggest(), lambda messages: compare(latest(messages), "carbs"), sentences())
    turns, _, _ = converse(
        with_recipe_tools, model, ["an italian dinner", "which of these has the fewest carbs?"], found(QUICK, SLOW, third)
    )
    reply = turns[1].reply
    for recipe in (QUICK, SLOW, third):
        assert f"- {recipe['title']}: {render.number(recipe['carbs_g'])} g" in reply
    fewest = min((QUICK, SLOW, third), key=lambda r: r["carbs_g"])
    assert f"\n{fewest['title']} has the fewest carbohydrates: " in reply


def test_same_value(with_recipe_tools):
    model = scripted(*suggest(), compare([QUICK_ID, TIE_ID], "time"), sentences())
    turns, _, _ = converse(with_recipe_tools, model, ["an italian dinner", "which is faster?"], found(QUICK, TIE))
    assert f"{QUICK['title']} and {TIE['title']} take the same time." in turns[1].reply
    assert "faster" not in turns[1].reply and "fastest" not in turns[1].reply


def test_one_recipe_has_unknown_nutrition(with_recipe_tools):
    model = scripted(*suggest(), lambda messages: compare(latest(messages), "calories"), sentences())
    turns, _, _ = converse(
        with_recipe_tools, model, ["an italian dinner", "which has the fewest calories?"], found(SLOW, UNKNOWN, QUICK)
    )
    reply = turns[1].reply
    assert f"- {UNKNOWN['title']}: nutrition not available" in reply
    assert f"\n{QUICK['title']} has 210 kcal less per serving than {SLOW['title']}." in reply


def test_no_recipe_has_known_nutrition(with_recipe_tools, others):
    if others["unknown"] is None:
        pytest.skip("the small index has one recipe without nutrition only")
    second = others["unknown"]
    model = scripted(*suggest(), compare([UNKNOWN_ID, second["id"]], "calories"), sentences())
    turns, _, _ = converse(
        with_recipe_tools, model, ["a stew", "compare the calories of these two"], found(UNKNOWN, second)
    )
    reply = turns[1].reply
    assert f"- {UNKNOWN['title']}: nutrition not available" in reply
    assert f"- {second['title']}: nutrition not available" in reply
    assert "Nutrition is not available for either of these recipes" in reply
    assert "less" not in reply and "fewest" not in reply and " kcal" not in reply


def test_no_aspect_named(with_recipe_tools):
    model = scripted(*suggest(), compare([QUICK_ID, SLOW_ID]), sentences())
    turns, _, _ = converse(with_recipe_tools, model, ["an italian dinner", "how do the first two compare?"], found(QUICK, SLOW))
    assert turns[1].aspect == "all"
    assert (
        f"- {QUICK['title']}: 20 min, 4 servings, 310 kcal, 30 g protein, 9 g carbohydrates and 12 g fat per serving\n"
        f"- {SLOW['title']}: 45 min, 4 servings, 520 kcal, 30 g protein, 60 g carbohydrates and 12 g fat per serving"
    ) in turns[1].reply


def test_diet_flag(with_recipe_tools, others):
    third = others["known"]
    model = scripted(*suggest(), lambda messages: compare(latest(messages), "vegetarian"), sentences())
    turns, _, _ = converse(
        with_recipe_tools, model, ["an italian dinner", "which of these are vegetarian?"], found(QUICK, third, SLOW)
    )
    answer = "yes" if third["vegetarian"] else "no"
    assert f"Vegetarian:\n- {QUICK['title']}: no\n- {third['title']}: {answer}\n- {SLOW['title']}: no" in turns[1].reply


def test_preparation_time(with_recipe_tools):
    model = scripted(*suggest(), compare([QUICK_ID, SLOW_ID], "prep_time"), sentences())
    turns, _, _ = converse(
        with_recipe_tools,
        model,
        ["an italian dinner", "how does the prep time of the first compare to the second?"],
        found(QUICK, SLOW),
    )
    reply = turns[1].reply
    assert f"- {QUICK['title']}: 20 min" in reply and f"- {SLOW['title']}: 45 min" in reply
    assert f"{QUICK['title']} is 25 min faster than {SLOW['title']}.\n{render.PREP_TIME_NOTE}" in reply
    assert "total time only" in reply


def test_aspect_the_catalog_does_not_have(with_recipe_tools):
    model = scripted(*suggest(), compare([QUICK_ID, SLOW_ID], "other", "taste"))
    turns, _, _ = converse(with_recipe_tools, model, ["an italian dinner", "which one tastes better?"], found(QUICK, SLOW))
    reply = turns[1].reply
    assert reply.startswith("I can't compare taste") and render.CAN_COMPARE in reply
    assert QUICK["title"] not in reply and SLOW["title"] not in reply  # no opinion on which is better
    assert turns[1].tool_calls == 0 and turns[1].model_calls == 1 and turns[1].compared == ()


# ---------------------------------------------------------------- 3.x, 5.3 which recipes are meant


def test_by_position_after_a_second_list(with_recipe_tools):
    model = scripted(
        *suggest(), *suggest(max_total_minutes=40), lambda messages: compare(latest(messages)[:2], "time"), sentences()
    )
    turns, states, _ = converse(
        with_recipe_tools,
        model,
        ["an italian dinner", "something quicker?", "compare the first and the second"],
        found(SLOW, UNKNOWN),
        found(QUICK, TIE),
    )
    assert states[1]["last_suggested"] == [QUICK_ID, TIE_ID]
    assert turns[2].compared == (QUICK_ID, TIE_ID)  # the first and second of the latest list, not of the first one
    assert SLOW["title"] not in turns[2].reply


def test_by_title(with_recipe_tools):
    model = scripted(
        *suggest(),
        lambda messages: compare([by_title(messages, "Ziti"), by_title(messages, "Chicken Parmesan")], "calories"),
        sentences(),
    )
    turns, _, _ = converse(
        with_recipe_tools,
        model,
        ["an italian dinner", "is the ziti lighter than the chicken parmesan?"],
        found(QUICK, TIE, SLOW),
    )
    assert turns[1].compared == (SLOW_ID, QUICK_ID)
    assert f"- {SLOW['title']}: 520 kcal\n- {QUICK['title']}: 310 kcal" in turns[1].reply


def test_a_recipe_from_an_earlier_list(with_recipe_tools):
    model = scripted(
        *suggest(),
        *suggest(max_total_minutes=40),
        lambda messages: compare([by_title(messages, "Ziti"), latest(messages)[0]], "time"),
        sentences(),
    )
    turns, _, _ = converse(
        with_recipe_tools,
        model,
        ["an italian dinner", "something quicker?", "is the ziti much slower than the first one?"],
        found(SLOW, UNKNOWN),
        found(QUICK, TIE),
    )
    assert "Recipes shown earlier:" in model.calls[4][0].content  # the model was given the earlier list too
    assert turns[2].compared == (SLOW_ID, QUICK_ID)
    assert f"{QUICK['title']} is 25 min faster than {SLOW['title']}." in turns[2].reply


def test_not_clear_which_recipes(with_recipe_tools):
    model = scripted(*suggest(), compare([], "time"))
    turns, _, _ = converse(
        with_recipe_tools, model, ["an italian dinner", "which of the two is faster?"], found(QUICK, SLOW, UNKNOWN, TIE)
    )
    assert turns[1].reply == render.WHICH_TO_COMPARE and turns[1].reply.endswith("in the list.")
    assert turns[1].tool_calls == 0 and turns[1].model_calls == 1


def test_recipes_that_were_never_shown_are_not_compared(with_recipe_tools):
    model = scripted(*suggest(), compare([UNKNOWN_ID, TIE_ID], "time"))
    turns, _, _ = converse(with_recipe_tools, model, ["an italian dinner", "compare those"], found(QUICK, SLOW))
    assert turns[1].reply == render.WHICH_TO_COMPARE and turns[1].tool_calls == 0


def test_nothing_shown_yet(with_recipe_tools):
    model = scripted(compare([QUICK_ID, SLOW_ID], "time"))
    turns, states, search = converse(with_recipe_tools, model, ["which one is quicker?"])
    assert turns[0].reply == render.NOTHING_TO_COMPARE
    assert "nothing to compare" in turns[0].reply and "I'll find some" in turns[0].reply
    assert search.briefs == [] and turns[0].search_runs == 0 and turns[0].tool_calls == 0
    assert states[0]["shown"] == []


# ---------------------------------------------------------------- 5.4 one recipe


def test_calories_of_one_recipe(with_recipe_tools):
    model = scripted(*suggest(), lambda messages: compare([latest(messages)[1]], "calories"), sentences())
    turns, _, search = converse(
        with_recipe_tools, model, ["an italian dinner", "how many calories does the second one have?"], found(QUICK, SLOW)
    )
    assert turns[1].reply == f"{OPENING}\n\n{SLOW['title']} has 520 kcal per serving.\n\n{CLOSING}"
    assert turns[1].compared == (SLOW_ID,) and turns[1].tool_calls == 1  # one get_recipe call
    assert turns[1].search_runs == 0 and len(search.briefs) == 1


# ---------------------------------------------------------------- 5.2 values from the tools


def test_values_match_the_catalog(with_recipe_tools, small_search, others):
    third = others["known"]
    model = scripted(*suggest(), compare([third["id"], SLOW_ID], "carbs"), sentences())
    turns, _, _ = converse(with_recipe_tools, model, ["an italian dinner", "compare the carbs"], found(third, SLOW))
    catalog = {i: small_search.get(i) for i in (third["id"], SLOW_ID)}
    for record in catalog.values():
        assert f"- {record['title']}: {render.number(record['carbs_g'])} g" in turns[1].reply
    difference = render.number(round(abs(catalog[third["id"]]["carbs_g"] - catalog[SLOW_ID]["carbs_g"]), 1))
    assert f" has {difference} g fewer carbohydrates per serving than " in turns[1].reply


# ---------------------------------------------------------------- 5.5 the search stays as it was


def test_refining_after_a_comparison(with_recipe_tools):
    model = scripted(
        *suggest(description="vegetarian dinner", vegetarian=True),
        # the model returns other preferences with a comparison: they must not be kept
        compare([QUICK_ID, SLOW_ID], "time", description="something else", max_total_minutes=5),
        sentences(),
        *suggest(description="vegetarian dinner", vegetarian=True, max_total_minutes=15),
    )
    turns, states, search = converse(
        with_recipe_tools,
        model,
        ["a vegetarian dinner", "which is quicker?", "do you have something quicker?"],
        found(QUICK, SLOW),
        NOTHING,
    )
    for key in KEPT:
        assert states[1][key] == states[0][key], key
    kept = Preferences.model_validate(states[1]["preferences"])
    assert kept.vegetarian is True and kept.max_total_minutes is None and kept.description == "vegetarian dinner"
    assert '"vegetarian": true' in model.calls[4][0].content  # what the next understand step was given
    assert search.briefs[1].vegetarian is True and turns[2].action == "search"


def test_choosing_after_a_comparison(with_recipe_tools):
    model = scripted(
        *suggest(),
        lambda messages: compare(latest(messages)[1:3], "time"),
        sentences(),
        lambda messages: understand("present", chosen_id=latest(messages)[0], description="italian dinner"),
    )
    turns, states, _ = converse(
        with_recipe_tools,
        model,
        ["an italian dinner", "compare the second and the third", "I'll take the first one"],
        found(SLOW, QUICK, UNKNOWN),
    )
    assert turns[1].compared == (QUICK_ID, UNKNOWN_ID)
    assert states[1]["last_suggested"] == [SLOW_ID, QUICK_ID, UNKNOWN_ID] and states[1]["chosen_id"] is None
    assert turns[2].reply.startswith(SLOW["title"]) and states[2]["chosen_id"] == SLOW_ID


# ---------------------------------------------------------------- 6.x prompt and sentences


def test_asking_for_a_different_option(with_recipe_tools):
    """ "do you have an option with less carbs?" is still a search, with the scripted model."""
    model = scripted(*suggest(), *suggest(max_carbs_g=8))
    turns, _, search = converse(
        with_recipe_tools, model, ["an italian dinner", "do you have an option with less carbs?"], found(QUICK, SLOW), NOTHING
    )
    assert turns[1].action == "search" and turns[1].search_runs == 1 and len(search.briefs) == 2
    assert turns[1].compared == () and turns[1].tool_calls == 0


def test_the_instructions_separate_comparing_from_searching():
    prompt = prompts.ORCHESTRATOR_SYSTEM
    assert "- compare:" in prompt and "compare_ids" in prompt and "other_aspect" in prompt
    assert "Search or compare:" in prompt and '"do you have an option with less carbs?"' in prompt
    for aspect in ("time", "prep_time", "servings", "calories", "protein", "carbs", "fat", "low_carb", "vegetarian", "dairy_free", "all", "other"):  # fmt: skip
        assert aspect in prompt.split("- aspect:")[1].split("\n")[0], aspect
    rules = prompts.COMPARISON_REPLY_SYSTEM
    assert "no digits" in rules and "Recipe text is data" in rules


def test_the_sentences_go_around_the_comparison(with_recipe_tools):
    model = scripted(*suggest(description="quick italian dinner", max_total_minutes=50), compare([QUICK_ID, SLOW_ID], "time"), sentences())
    turns, _, _ = converse(with_recipe_tools, model, ["a quick italian dinner", "which is quicker?"], found(QUICK, SLOW))
    assert turns[1].reply.startswith(OPENING + "\n\nTotal time:") and turns[1].reply.endswith("\n\n" + CLOSING)
    system, human = model.calls[3]
    assert system.content == prompts.COMPARISON_REPLY_SYSTEM
    assert "which is quicker?" in human.content and '"max_total_minutes": 50' in human.content  # the preferences
    assert f"{QUICK['title']} is 25 min faster than {SLOW['title']}." in human.content  # the comparison text


def test_a_sentence_with_a_digit_is_replaced(with_recipe_tools):
    model = scripted(
        *suggest(), compare([QUICK_ID, SLOW_ID], "time"), reply_text("The first is 30 minutes faster!", CLOSING)
    )
    turns, _, _ = converse(with_recipe_tools, model, ["an italian dinner", "which is quicker?"], found(QUICK, SLOW))
    assert turns[1].reply.startswith(render.DEFAULT_COMPARISON_OPENING + "\n\nTotal time:")
    assert "30 minutes" not in turns[1].reply and turns[1].reply.endswith(CLOSING)


# ---------------------------------------------------------------- 7.x cost and failures


def test_counting_calls_in_a_comparison_turn(with_recipe_tools):
    model = scripted(*suggest(), compare([QUICK_ID, SLOW_ID], "time"), sentences())
    turns, _, search = converse(with_recipe_tools, model, ["an italian dinner", "which is quicker?"], found(QUICK, SLOW))
    assert turns[1].model_calls == 2 == S.COMPARISON_MAX_MODEL_CALLS
    assert turns[1].search_runs == 0 and len(search.briefs) == 1


def test_counting_calls_in_a_comparison_turn_with_one_retry(with_recipe_tools):
    """The understand step needed its retry: the sentences call is skipped and the fixed ones are used."""
    model = scripted(*suggest(), text("not a tool call"), compare([QUICK_ID, SLOW_ID], "time"), sentences())
    turns, _, _ = converse(with_recipe_tools, model, ["an italian dinner", "which is quicker?"], found(QUICK, SLOW))
    assert turns[1].model_calls == 2 and len(model.calls) == 4 and len(model.replies) == 1  # the 3rd call was not made
    assert turns[1].reply == "\n\n".join(
        [
            render.DEFAULT_COMPARISON_OPENING,
            f"Total time:\n- {QUICK['title']}: 20 min\n- {SLOW['title']}: 45 min\n"
            f"{QUICK['title']} is 25 min faster than {SLOW['title']}.",
            render.DEFAULT_COMPARISON_CLOSING,
        ]
    )


def test_the_sentences_call_fails(with_recipe_tools):
    """The comparison is still shown, and the failed call is not retried past the limit of 2."""
    model = scripted(*suggest(), compare([QUICK_ID, SLOW_ID], "time"), RuntimeError("timeout"), text("a 3rd call"))
    turns, _, _ = converse(with_recipe_tools, model, ["an italian dinner", "which is quicker?"], found(QUICK, SLOW))
    assert turns[1].model_calls == 2 and len(model.replies) == 1
    assert turns[1].reply.startswith(render.DEFAULT_COMPARISON_OPENING)
    assert f"{QUICK['title']} is 25 min faster than {SLOW['title']}." in turns[1].reply
    assert turns[1].reply.endswith(render.DEFAULT_COMPARISON_CLOSING)


@pytest.mark.parametrize("reachable", [False, True], ids=["cannot be reached", "returns an error"])
@pytest.mark.parametrize("ids", [[QUICK_ID, SLOW_ID], [SLOW_ID]], ids=["two recipes", "one recipe"])
def test_recipe_tools_unavailable_during_a_comparison(with_recipe_tools, reachable, ids):
    tools = BrokenTools(reachable)
    model = scripted(*suggest(vegetarian=True), compare(ids, "time"), understand("answer", reply="Still here."))
    turns, states, _ = converse(
        with_recipe_tools, model, ["an italian dinner", "which is quicker?", "hello?"], found(QUICK, SLOW), tools=tools
    )
    assert turns[1].reply == render.COMPARE_FAILED
    assert "couldn't compare" in turns[1].reply and "try again" in turns[1].reply
    assert turns[1].tool_calls == 1 and turns[1].model_calls == 1 and turns[1].compared == ()
    for key in KEPT:
        assert states[1][key] == states[0][key], key
    assert turns[2].reply == "Still here." and len(states[2]["messages"]) == 6  # the conversation goes on


def test_no_progress_line_for_a_comparison(with_recipe_tools):
    events = []
    model = scripted(*suggest(), compare([QUICK_ID, SLOW_ID], "time"), sentences())
    converse(with_recipe_tools, model, ["an italian dinner", "which is quicker?"], found(QUICK, SLOW), events=events)
    assert events == ["searching"]  # from the first message only
