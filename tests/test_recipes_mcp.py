"""Recipes MCP server (spec recipes-mcp): tool tests through FastMCP's in-memory client,
against a small index built from the fixture recipes (design D10)."""

import pytest

from tastyai.data import settings as S
from tastyai.data.settings import Paths
from tastyai.recipes_mcp.__main__ import BUILD_COMMAND, open_search
from tastyai.recipes_mcp.models import Recipe, RecipeSummary, compare
from tastyai.recipes_mcp.server import INTERNAL_ERROR, build_server
from tests.conftest import MCP_ROWS, QUICK_ID, SLOW_ID, TIE_ID, UNKNOWN_ID, McpTestClient, error_text

QUICK, SLOW, UNKNOWN, TIE = MCP_ROWS
TOOLS = {"search_recipes", "get_recipe", "compare_recipes"}

# ================================================================ no model needed

# ---------------------------------------------------------------- 1.2, 4.1, 4.2 result records


def test_records_build_from_a_catalog_row():
    summary = RecipeSummary.model_validate({**QUICK, "score": 0.71})
    assert (summary.id, summary.total_minutes, summary.score) == (QUICK_ID, 20, 0.71)
    recipe = Recipe.model_validate(QUICK)
    assert recipe.ingredients == QUICK["ingredients"] and recipe.link == QUICK["link"]
    comparison = compare([QUICK, SLOW])
    assert [r.id for r in comparison.recipes] == [QUICK_ID, SLOW_ID]


def test_search_result_record_has_the_spec_fields_only():
    assert set(RecipeSummary.model_fields) == {
        "id", "title", "description", "cuisine", "meal_type", "time_known", "total_minutes", "servings",
        "nutrition_known", "kcal", "protein_g", "carbs_g", "fat_g", "low_carb", "vegetarian",
        "dairy_free", "score",
    }
    assert not {"ingredients", "directions"} & set(RecipeSummary.model_fields)


# ---------------------------------------------------------------- 7.2, 7.3 comparison rules


def test_compare_names_fastest_and_lowest():
    comparison = compare([SLOW, QUICK])
    assert comparison.fastest_id == QUICK_ID
    assert comparison.fewest_carbs_id == QUICK_ID and comparison.fewest_kcal_id == QUICK_ID


def test_compare_ties_go_to_the_recipe_given_first():
    assert QUICK["total_minutes"] == TIE["total_minutes"] and QUICK["carbs_g"] == TIE["carbs_g"]
    first = compare([TIE, QUICK])
    assert (first.fastest_id, first.fewest_carbs_id, first.fewest_kcal_id) == (TIE_ID, TIE_ID, TIE_ID)
    second = compare([QUICK, TIE])
    assert (second.fastest_id, second.fewest_carbs_id, second.fewest_kcal_id) == (QUICK_ID, QUICK_ID, QUICK_ID)


def test_compare_leaves_unknown_nutrition_out():
    comparison = compare([UNKNOWN, SLOW])
    unknown = comparison.recipes[0]
    assert unknown.nutrition_known is False and unknown.kcal is None and unknown.carbs_g is None
    assert comparison.fastest_id == UNKNOWN_ID  # time is still compared
    assert comparison.fewest_carbs_id == SLOW_ID and comparison.fewest_kcal_id == SLOW_ID
    nothing_known = compare([UNKNOWN, {**UNKNOWN, "id": "rnlg-1"}])
    assert nothing_known.fewest_carbs_id is None and nothing_known.fewest_kcal_id is None


# ---------------------------------------------------------------- 3.1, 8.3 one search object; unexpected errors


class SpySearch:
    """Stands in for RecipeSearch: records calls and can be told to fail."""

    def __init__(self):
        self.calls, self.fail = [], False

    def search(self, query, filters=None, limit=None):
        self.calls.append(("search", query))
        if self.fail:
            raise RuntimeError("database exploded at /secret/path")
        return [{**QUICK, "score": 0.9}]

    def get(self, recipe_id):
        self.calls.append(("get", recipe_id))
        return {r["id"]: r for r in MCP_ROWS}.get(recipe_id)


def test_every_call_uses_the_one_search_object():
    spy = SpySearch()
    client = McpTestClient(build_server(spy))
    client.call("search_recipes", query="chicken")
    client.call("get_recipe", recipe_id=QUICK_ID)
    assert spy.calls == [("search", "chicken"), ("get", QUICK_ID)]


def test_unexpected_failure_becomes_a_short_tool_error_and_the_server_keeps_running(caplog):
    spy = SpySearch()
    client = McpTestClient(build_server(spy))
    spy.fail = True
    with caplog.at_level("ERROR", logger="tastyai.recipes_mcp"):
        failed = client.call("search_recipes", query="chicken")
    assert error_text(failed) == INTERNAL_ERROR
    assert "secret" not in error_text(failed)
    assert "database exploded" in caplog.text  # the detail is logged, not sent to the agent
    spy.fail = False
    assert client.call("search_recipes", query="chicken").structured_content["count"] == 1


# ---------------------------------------------------------------- 3.2 index missing


def test_open_search_without_an_index_names_the_build_command(tmp_path):
    with pytest.raises(FileNotFoundError, match=BUILD_COMMAND):
        open_search(Paths(tmp_path / "data"))


# ================================================================ small index (loads the model)

slow = pytest.mark.slow


# ---------------------------------------------------------------- 2.1 the test index


@slow
def test_small_index_can_be_searched(small_search):
    assert small_search.search("chicken dinner", limit=3)


# ---------------------------------------------------------------- 2.2, 9.1, 9.2 the tools and their descriptions


@slow
def test_listing_the_tools(mcp):
    tools = {t.name: t for t in mcp.list_tools()}
    assert set(tools) == TOOLS
    for tool in tools.values():
        assert tool.description and len(tool.description) > 40, tool.name
        properties = tool.input_schema["properties"]
        assert properties, tool.name
        for name, schema in properties.items():
            assert schema.get("description"), f"{tool.name}.{name}"


@slow
def test_search_inputs_are_flat_and_state_their_ranges(mcp):
    tool = {t.name: t for t in mcp.list_tools()}["search_recipes"]
    properties = tool.input_schema["properties"]
    assert set(properties) == {
        "query", "max_total_minutes", "max_carbs_g", "max_kcal", "low_carb", "vegetarian", "dairy_free", "limit",
    }
    assert tool.input_schema["required"] == ["query"]
    assert "minutes" in properties["max_total_minutes"]["description"]
    assert "grams" in properties["max_carbs_g"]["description"]
    assert "kcal" in properties["max_kcal"]["description"]
    assert f"between {S.MIN_SEARCH_LIMIT} and {S.MAX_SEARCH_LIMIT}" in properties["limit"]["description"]


@slow
def test_search_description_covers_language_and_cuisine(mcp):
    description = {t.name: t for t in mcp.list_tools()}["search_recipes"].description
    assert "any language" in description
    assert "cuisine in the query" in description


# ---------------------------------------------------------------- 5.x search tool


@slow
def test_query_with_a_time_limit_and_a_diet_flag(mcp):
    result = mcp.call("search_recipes", query="low-carb Italian dinner", max_total_minutes=30, low_carb=True)
    recipes = result.structured_content["recipes"]
    assert recipes and not result.is_error
    assert all(r["total_minutes"] <= 30 for r in recipes)
    assert all(r["low_carb"] for r in recipes)
    assert {QUICK_ID, TIE_ID} <= {r["id"] for r in recipes}  # ranked by meaning: the two matching dishes are found


@slow
def test_reading_a_field(mcp):
    content = mcp.call("search_recipes", query="chicken").structured_content
    assert content["count"] == len(content["recipes"]) > 0
    first = content["recipes"][0]
    assert isinstance(first["total_minutes"], int) and isinstance(first["score"], float)
    assert set(first) == set(RecipeSummary.model_fields)


@slow
def test_default_number_of_results(mcp):
    content = mcp.call("search_recipes", query="dinner").structured_content
    assert content["count"] == len(content["recipes"]) == S.DEFAULT_SEARCH_LIMIT == 10


@slow
def test_result_limit_is_respected(mcp):
    assert mcp.call("search_recipes", query="dinner", limit=3).structured_content["count"] == 3
    assert mcp.call("search_recipes", query="dinner", limit=S.MAX_SEARCH_LIMIT).structured_content["count"] == 25


@slow
def test_impossible_limits_give_an_empty_list_not_an_error(mcp):
    result = mcp.call("search_recipes", query="anything", low_carb=True, max_total_minutes=1)
    assert result.is_error is False
    assert result.structured_content == {"recipes": [], "count": 0}


@slow
def test_nutrition_limits(mcp):
    recipes = mcp.call("search_recipes", query="italian dinner", max_carbs_g=10, max_kcal=400).structured_content["recipes"]
    assert recipes
    assert all(r["nutrition_known"] and r["carbs_g"] <= 10 and r["kcal"] <= 400 for r in recipes)


# ---------------------------------------------------------------- 6.x get tool


@slow
def test_get_a_recipe_returned_by_a_search(mcp):
    found = mcp.call("search_recipes", query="chicken parmesan", limit=1).structured_content["recipes"][0]
    recipe = mcp.call("get_recipe", recipe_id=found["id"]).structured_content
    assert recipe["id"] == found["id"]
    assert recipe["ingredients"] and recipe["directions"] and recipe["link"]
    assert set(recipe) == set(Recipe.model_fields)


@slow
def test_unknown_id(mcp):
    result = mcp.call("get_recipe", recipe_id="rnlg-999999999")
    assert "rnlg-999999999" in error_text(result) and "not found" in error_text(result)
    assert mcp.call("get_recipe", recipe_id=QUICK_ID).structured_content["id"] == QUICK_ID  # still running


# ---------------------------------------------------------------- 7.x compare tool


@slow
def test_compare_two_recipes(mcp):
    content = mcp.call("compare_recipes", recipe_ids=[SLOW_ID, QUICK_ID]).structured_content
    assert [(r["id"], r["total_minutes"]) for r in content["recipes"]] == [(SLOW_ID, 45), (QUICK_ID, 20)]
    assert content["fastest_id"] == QUICK_ID
    assert content["fewest_carbs_id"] == QUICK_ID and content["fewest_kcal_id"] == QUICK_ID
    for field in ("title", "servings", "kcal", "protein_g", "carbs_g", "fat_g", "low_carb", "vegetarian", "dairy_free"):
        assert field in content["recipes"][0]


@slow
def test_compare_with_unknown_nutrition(mcp):
    content = mcp.call("compare_recipes", recipe_ids=[UNKNOWN_ID, SLOW_ID, QUICK_ID]).structured_content
    unknown = content["recipes"][0]
    assert unknown["nutrition_known"] is False and unknown["carbs_g"] is None and unknown["kcal"] is None
    assert content["fewest_carbs_id"] == QUICK_ID and content["fewest_kcal_id"] == QUICK_ID


@slow
def test_compare_with_an_id_that_is_not_in_the_catalog(mcp):
    result = mcp.call("compare_recipes", recipe_ids=[QUICK_ID, "rnlg-999999999", "rnlg-888888888"])
    text = error_text(result)
    assert "rnlg-999999999" in text and "rnlg-888888888" in text and QUICK_ID not in text
    assert not result.structured_content  # no partial comparison


# ---------------------------------------------------------------- 8.x input checks


@slow
def test_result_limit_too_high(mcp):
    text = error_text(mcp.call("search_recipes", query="dinner", limit=500))
    assert "limit" in text and "between 1 and 25" in text and "500" in text
    assert "between 1 and 25" in error_text(mcp.call("search_recipes", query="dinner", limit=0))


@slow
def test_empty_query(mcp):
    assert "query is required" in error_text(mcp.call("search_recipes", query=""))
    assert "query is required" in error_text(mcp.call("search_recipes", query="   "))


@slow
@pytest.mark.parametrize("name", ["max_total_minutes", "max_carbs_g", "max_kcal"])
def test_numeric_limits_must_be_positive(mcp, name):
    for value in (0, -5):
        text = error_text(mcp.call("search_recipes", query="dinner", **{name: value}))
        assert name in text and "greater than 0" in text


@slow
def test_only_one_recipe_to_compare(mcp):
    assert "between 2 and 5" in error_text(mcp.call("compare_recipes", recipe_ids=[QUICK_ID]))
    six = [QUICK_ID, SLOW_ID, UNKNOWN_ID, TIE_ID, QUICK_ID, SLOW_ID]
    assert "between 2 and 5" in error_text(mcp.call("compare_recipes", recipe_ids=six))


@slow
def test_the_server_survives_a_bad_call(mcp):
    assert mcp.call("search_recipes", query="dinner", limit=500).is_error
    assert mcp.call("search_recipes", query="dinner").structured_content["recipes"]


@slow
def test_two_searches_sent_together_are_both_correct(mcp):
    alone = [
        mcp.call("search_recipes", query=q, limit=5).structured_content["recipes"]
        for q in ("chicken parmesan", "chocolate dessert")
    ]
    together = mcp.call_together(
        [("search_recipes", {"query": "chicken parmesan", "limit": 5}),
         ("search_recipes", {"query": "chocolate dessert", "limit": 5})] * 3
    )
    for i, result in enumerate(together):
        assert [r["id"] for r in result.structured_content["recipes"]] == [r["id"] for r in alone[i % 2]]


# ---------------------------------------------------------------- 3.3 standard output stays clean


@slow
def test_a_tool_call_writes_nothing_to_standard_output(mcp, capfd):
    capfd.readouterr()
    mcp.call("search_recipes", query="dinner")
    mcp.call("get_recipe", recipe_id="rnlg-999999999")
    assert capfd.readouterr().out == ""
