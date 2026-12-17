"""Change fix-unreliable-total-time, groups 5 and 6: search and the recipe tools with unknown time.

The small index holds two hand-written recipes whose time is unknown, both about beef ragu,
and fixture recipes of both kinds.
"""

import pytest

from tastyai.data.search import Filters
from tastyai.recipes_mcp.models import Recipe, RecipeSummary, compare
from tests.conftest import MCP_ROWS, SLOW_ID, TIMELESS_ID, TIMELESS_ROWS, TIMELESS_TOO_ID, UNKNOWN_ID

QUICK, SLOW, UNKNOWN, TIE = MCP_ROWS
TIMELESS, TIMELESS_TOO = TIMELESS_ROWS
RAGU = "slow simmered beef ragu with pappardelle"
slow = pytest.mark.slow

# ================================================================ no index needed


def test_the_hand_written_rows_have_unknown_time():
    for row in TIMELESS_ROWS:
        assert row["time_known"] is False and row["total_minutes"] is None and "minutes" not in row["description"]
    assert all(row["time_known"] for row in MCP_ROWS)


def test_records_hold_unknown_time():
    summary = RecipeSummary.model_validate({**TIMELESS, "score": 0.5})
    assert summary.time_known is False and summary.total_minutes is None
    recipe = Recipe.model_validate(TIMELESS)
    assert recipe.time_known is False and recipe.total_minutes is None and recipe.time_source == "no_duration"
    assert Recipe.model_validate(QUICK).total_minutes == 20


def test_compare_leaves_unknown_time_out_of_the_fastest():
    comparison = compare([TIMELESS, SLOW])
    first = comparison.recipes[0]
    assert first.time_known is False and first.total_minutes is None
    assert comparison.fastest_id == SLOW_ID
    assert comparison.fewest_carbs_id == TIMELESS_ID  # its nutrition is still compared


def test_compare_names_no_fastest_when_no_time_is_known():
    comparison = compare([TIMELESS, TIMELESS_TOO])
    assert comparison.fastest_id is None
    assert [r.id for r in comparison.recipes] == [TIMELESS_ID, TIMELESS_TOO_ID]
    assert comparison.fewest_carbs_id == TIMELESS_ID and comparison.fewest_kcal_id == TIMELESS_ID


def test_a_time_limit_adds_the_known_time_condition():
    with_limit = Filters(max_total_minutes=30).to_qdrant()
    assert {c.key for c in with_limit.must} == {"total_minutes", "time_known"}
    assert Filters().to_qdrant() is None
    assert {c.key for c in Filters(low_carb=True).to_qdrant().must} == {"low_carb"}


# ================================================================ search on the small index


@slow
def test_unknown_time_and_no_time_limit(small_search):
    results = small_search.search(RAGU, limit=5)
    assert results[0]["id"] == TIMELESS_ID  # the best match has unknown time
    assert results[0]["time_known"] is False and results[0]["total_minutes"] is None


@slow
def test_unknown_time_and_a_time_limit(small_search):
    results = small_search.search(RAGU, Filters(max_total_minutes=600), limit=25)
    assert results
    assert TIMELESS_ID not in {r["id"] for r in results} and TIMELESS_TOO_ID not in {r["id"] for r in results}
    assert all(r["time_known"] is True and r["total_minutes"] <= 600 for r in results)


@slow
def test_the_small_index_holds_fixture_recipes_of_both_kinds(small_search):
    everything = small_search.search("food", limit=200)
    assert len(everything) == 126
    unknown = [r for r in everything if not r["time_known"]]
    assert len(unknown) > 2  # more than the two hand-written ones
    assert all(r["total_minutes"] is None for r in unknown)
    assert all(isinstance(r["total_minutes"], int) and r["total_minutes"] > 0 for r in everything if r["time_known"])
    limited = small_search.search("food", Filters(max_total_minutes=10_000), limit=200)
    assert len(limited) == len(everything) - len(unknown)


# ================================================================ the tools


def _record_properties(schema: dict) -> dict:
    """The fields of the recipe record in a tool's output schema, wherever the schema keeps it."""
    found = []

    def walk(node):
        if isinstance(node, dict):
            if "time_known" in node.get("properties", {}):
                found.append(node["properties"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(schema)
    assert found, "no recipe record in the output schema"
    return found[0]


@slow
def test_output_schemas_show_the_time_marker(mcp):
    tools = {tool.name: tool for tool in mcp.list_tools()}
    records = {name: _record_properties(tools[name].output_schema) for name in ("search_recipes", "compare_recipes", "get_recipe")}
    for properties in records.values():
        assert properties["time_known"]["type"] == "boolean"
        assert {"type": "null"} in properties["total_minutes"]["anyOf"]
        assert "unknown" in properties["total_minutes"]["description"]
    assert "time_source" in records["get_recipe"] and "score" in records["search_recipes"]
    assert "unknown time" in tools["search_recipes"].input_schema["properties"]["max_total_minutes"]["description"]


@slow
def test_search_tool_returns_a_recipe_with_unknown_time(mcp):
    recipes = mcp.call("search_recipes", query=RAGU, limit=3).structured_content["recipes"]
    assert recipes[0]["id"] == TIMELESS_ID
    assert recipes[0]["time_known"] is False and recipes[0]["total_minutes"] is None


@slow
def test_search_tool_with_a_time_limit_returns_known_times_only(mcp):
    recipes = mcp.call("search_recipes", query=RAGU, max_total_minutes=600, limit=25).structured_content["recipes"]
    assert recipes and TIMELESS_ID not in {r["id"] for r in recipes}
    assert all(r["time_known"] is True and isinstance(r["total_minutes"], int) for r in recipes)


@slow
def test_compare_tool_with_a_recipe_with_unknown_time(mcp):
    content = mcp.call("compare_recipes", recipe_ids=[SLOW_ID, TIMELESS_ID]).structured_content
    slow_recipe, timeless = content["recipes"]
    assert (slow_recipe["total_minutes"], slow_recipe["time_known"]) == (45, True)
    assert timeless["time_known"] is False and timeless["total_minutes"] is None
    assert content["fastest_id"] == SLOW_ID


@slow
def test_compare_tool_with_no_known_time(mcp):
    result = mcp.call("compare_recipes", recipe_ids=[TIMELESS_ID, TIMELESS_TOO_ID])
    assert not result.is_error
    content = result.structured_content
    assert content["fastest_id"] is None
    assert [r["id"] for r in content["recipes"]] == [TIMELESS_ID, TIMELESS_TOO_ID]
    assert content["fewest_carbs_id"] == TIMELESS_ID and content["fewest_kcal_id"] == TIMELESS_ID
    assert all(r["kcal"] is not None and r["servings"] == 4 for r in content["recipes"])


@slow
def test_compare_tool_time_and_nutrition_unknown_together(mcp):
    content = mcp.call("compare_recipes", recipe_ids=[UNKNOWN_ID, TIMELESS_ID]).structured_content
    assert content["fastest_id"] == UNKNOWN_ID  # the only one with a known time
    assert content["fewest_carbs_id"] == TIMELESS_ID  # the only one with known nutrition


@slow
def test_get_tool_returns_a_recipe_with_unknown_time(mcp):
    content = mcp.call("get_recipe", recipe_id=TIMELESS_ID).structured_content
    assert content["time_known"] is False and content["total_minutes"] is None
    assert content["time_source"] == "no_duration"
    assert content["ingredients"] == TIMELESS["ingredients"] and content["directions"] == TIMELESS["directions"]
