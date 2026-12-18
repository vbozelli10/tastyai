"""The number of recipes asked for, and "something with X?" as a search
(spec conversation-orchestrator; fix-evaluation-findings tasks 6.x and 7.x).

The scripted model stands in for the orchestrator's model and the translator; a stub stands in
for the search agent, and records each brief.
"""

from tastyai.agents import prompts, render
from tastyai.agents.records import Preferences, SearchResult, Understanding, build_brief, recipes_wanted
from tastyai.data import settings as S
from tests.conftest import MCP_ROWS
from tests.scripted import call, reply_text, scripted
from tests.test_orchestrator import StubSearch, found, talk
from tests.test_orchestrator_language import spanish

QUICK, SLOW, UNKNOWN, TIE = MCP_ROWS


def searching(asked=None, language=None, **preferences):
    """The understand step of a search, with the number of recipes the message asked for."""
    extra = {"recipes_wanted": asked} if asked is not None else {}
    if language is not None:
        extra["language"] = language
    return call("understand", action="search", preferences=preferences, reply="", **extra)


def rows(n):
    """`n` different recipes, made from the quick one."""
    return [{**QUICK, "id": f"rnlg-{900 + i}", "title": f"Quick Breakfast Number {chr(65 + i)}"} for i in range(n)]


# ---------------------------------------------------------------- 6.1 the field


def test_the_understanding_has_the_number_asked_for():
    assert "recipes_wanted" in Understanding.model_json_schema()["properties"]
    assert Understanding.model_validate({"action": "search", "preferences": {}, "recipes_wanted": 5}).recipes_wanted == 5
    for value, expected in ((None, None), ("4", 4), (4.0, 4), ("five", None), (True, None), (0, 0)):
        record = {"action": "search", "preferences": {}, "recipes_wanted": value}
        assert Understanding.model_validate(record).recipes_wanted == expected, value
    assert Understanding.model_validate({"action": "search", "preferences": {}}).recipes_wanted is None


def test_the_prompt_says_how_to_fill_it_in():
    text = prompts.ORCHESTRATOR_SYSTEM
    assert "recipes_wanted" in text and '"show me five quick breakfasts" is 5' in text
    assert "a number of people or servings is not one" in text


# ---------------------------------------------------------------- 6.2 to 6.4 the brief


def test_a_number_of_recipes_asked_for():
    """Scenario "A number of recipes asked for"."""
    search = StubSearch(found(*rows(5)))
    model = scripted(searching(5, description="quick breakfast", max_total_minutes=15), reply_text())
    talk(model, ["show me five quick breakfast ideas"], search)
    assert search.briefs[0].wanted == 5


def test_no_number_and_more_than_five():
    """Scenarios "No number asked for" and "More than five asked for"."""
    assert [recipes_wanted(n) for n in (None, 0, -2, 1, 3, 5, 12)] == [3, 3, 3, 1, 3, 5, 5]
    preferences = Preferences(description="pasta")
    assert build_brief(preferences, []).wanted == S.DEFAULT_RECIPES_WANTED
    assert build_brief(preferences, [], asked=12).wanted == S.MAX_RECIPES_WANTED
    search = StubSearch(found(*rows(5)))
    talk(scripted(searching(10, description="pasta"), reply_text()), ["give me ten pasta recipes"], search)
    assert search.briefs[0].wanted == 5


def test_the_number_is_not_kept_for_the_next_search():
    """Scenario "The number is not kept for the next search"."""
    search = StubSearch(found(*rows(5)), found(QUICK))
    model = scripted(
        searching(5, description="quick breakfast"), reply_text(),
        searching(description="quick breakfast", max_total_minutes=5), reply_text(),
    )  # fmt: skip
    talk(model, ["show me five quick breakfasts", "something quicker?"], search)
    assert [b.wanted for b in search.briefs] == [5, 3]


# ---------------------------------------------------------------- 6.5 to 6.9 the reply


def test_five_asked_for_five_found():
    """Scenario "Five asked for, five found"."""
    five = rows(5)
    model = scripted(searching(5, description="quick breakfast"), reply_text())
    turns, state, _, _ = talk(model, ["show me five quick breakfast ideas"], StubSearch(found(*five)))
    assert all(f"{n}. {row['title']} - 20 min" in turns[0].reply for n, row in enumerate(five, start=1))
    assert [r["id"] for r in state["shown"]] == [row["id"] for row in five] and len(state["last_suggested"]) == 5
    assert "I found" not in turns[0].reply and "at most" not in turns[0].reply


def test_five_asked_for_two_found():
    """Scenario "Five asked for, two found"."""
    model = scripted(searching(5, description="italian dinner"), reply_text())
    turns, _, _, _ = talk(model, ["show me five italian dinners"], StubSearch(found(QUICK, SLOW)))
    assert "I found 2 recipes that fit." in turns[0].reply
    assert render.count_note(5, 1) == "I found 1 recipe that fits."


def test_ten_asked_for():
    """Scenario "Ten asked for"."""
    model = scripted(searching(10, description="pasta"), reply_text())
    turns, _, _, _ = talk(model, ["give me ten pasta recipes"], StubSearch(found(*rows(5))))
    assert "I show at most 5 recipes at a time." in turns[0].reply and "I found" not in turns[0].reply
    assert render.count_note(10, 3) == "I found 3 recipes that fit. I show at most 5 recipes at a time."


def test_no_sentence_when_no_number_was_asked_for():
    """Scenarios "Three recipes found" and "Fewer found when no number was asked for"."""
    for result in (found(QUICK, SLOW, TIE), found(QUICK, SLOW)):
        model = scripted(searching(description="italian dinner"), reply_text())
        turns, _, _, _ = talk(model, ["an italian dinner"], StubSearch(result))
        assert "I found" not in turns[0].reply and "at most" not in turns[0].reply
    assert render.count_note(None, 2) == "" and render.count_note(3, 3) == ""
    empty = SearchResult(outcome="found", recipes=[])
    assert render.suggestions_reply("Here.", empty, "Which?") == render.suggestions_reply("Here.", empty, "Which?", None)


def test_a_number_asked_for_in_another_language():
    """Scenario "A number asked for in another language": the note is translated with the reply."""
    from tests.test_orchestrator_language import SPANISH

    SPANISH.append(("I found 2 recipes that fit.", "Encontré 2 recetas que encajan."))
    try:
        search = StubSearch(found(QUICK, SLOW))
        model = scripted(searching(4, language="es", description="vegetarian dinner", vegetarian=True), reply_text(), spanish())
        turns, _, _, _ = talk(model, ["muéstrame cuatro cenas vegetarianas"], search)
    finally:
        SPANISH.pop()
    assert search.briefs[0].wanted == 4
    assert turns[0].translated and turns[0].english_lines == 0
    assert "Encontré 2 recetas que encajan." in turns[0].reply
    assert "I found 2 recipes that fit." in turns[0].english_reply


# ---------------------------------------------------------------- 7.x "something with X?"


def test_the_prompt_says_asking_for_an_ingredient_is_a_search():
    text = prompts.ORCHESTRATOR_SYSTEM
    assert '"something with beef?"' in text and '"anything with pasta?"' in text and '"¿algo con pollo?"' in text
    assert "even when a recipe shown already has it" in text
    assert '"does the second one have beef?"' in text  # a question about a recipe shown stays compare


def test_asking_for_an_ingredient_after_a_list():
    """Scenarios "Asking for an ingredient after a list" and "Asking for a dish in Spanish"."""
    beef = {**SLOW, "title": "Beef And Pasta Bake"}
    search = StubSearch(found(QUICK, beef, TIE), found(SLOW), found(QUICK))
    model = scripted(
        searching(description="dinner"), reply_text(),
        searching(description="dinner with beef"), reply_text(),
        searching(language="es", description="pasta dinner"), reply_text(), spanish(),
    )  # fmt: skip
    turns, _, _, _ = talk(model, ["a dinner", "something with beef?", "¿algo con pasta?"], search)
    assert [t.action for t in turns] == ["search", "search", "search"]
    second = search.briefs[1]
    assert "beef" in second.description
    assert set(second.exclude_ids) == {QUICK["id"], beef["id"], TIE["id"]}  # the recipes already shown
    assert QUICK["id"] in search.briefs[2].exclude_ids
