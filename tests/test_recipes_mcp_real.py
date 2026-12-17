"""Recipes MCP tools against the real 30,000-recipe index (design D10).

Skipped when the index has not been built. This module opens the index itself and
closes it at the end, because only one client can have it open.
"""

import statistics
import time

import pytest

from tastyai.data import settings as S
from tests.conftest import McpTestClient

pytestmark = [pytest.mark.full_data, pytest.mark.slow]


@pytest.fixture(scope="module")
def real_mcp(recipe_search) -> McpTestClient:
    from tastyai.recipes_mcp.server import build_server

    recipe_search.search("warm-up", limit=1)
    return McpTestClient(build_server(recipe_search))


def test_query_in_spanish(real_mcp):
    recipes = real_mcp.call("search_recipes", query="cena italiana baja en carbohidratos").structured_content["recipes"]
    assert sum(r["cuisine"] == "italian" for r in recipes[:5]) >= 3


def test_time_limit_and_diet_flag_on_the_real_catalog(real_mcp):
    content = real_mcp.call(
        "search_recipes", query="low-carb Italian dinner", max_total_minutes=30, low_carb=True
    ).structured_content
    assert content["count"] == S.DEFAULT_SEARCH_LIMIT
    assert all(r["total_minutes"] <= 30 and r["low_carb"] for r in content["recipes"])


def test_search_then_get_then_compare(real_mcp):
    found = real_mcp.call("search_recipes", query="chicken cacciatore", limit=3).structured_content["recipes"]
    ids = [r["id"] for r in found]
    recipe = real_mcp.call("get_recipe", recipe_id=ids[0]).structured_content
    assert recipe["ingredients"] and recipe["directions"] and recipe["link"]
    comparison = real_mcp.call("compare_recipes", recipe_ids=ids).structured_content
    assert [r["id"] for r in comparison["recipes"]] == ids
    timed = [r for r in found if r["time_known"]]  # a recipe with unknown time is never the fastest
    assert comparison["fastest_id"] == (min(timed, key=lambda r: r["total_minutes"])["id"] if timed else None)


QUERIES = [
    "low-carb Italian dinner", "quick vegetarian lunch", "cena italiana baja en carbohidratos",
    "spicy chicken tacos", "chocolate dessert", "healthy breakfast", "salmon with lemon",
    "comida mexicana rápida", "soupe de légumes", "easy pasta for kids", "dairy-free curry",
    "summer salad with fruit", "slow cooker beef", "pizza casera", "high protein snack",
    "gluten free bread", "thai noodle soup", "grilled vegetables", "kids birthday cake", "sopa de pollo",
]


def test_twenty_searches_have_a_median_under_500_ms(real_mcp):
    assert len(set(QUERIES)) == 20
    times = []
    for i, query in enumerate(QUERIES):
        arguments = {"query": query, **({"max_total_minutes": 45} if i % 2 else {})}
        started = time.perf_counter()
        result = real_mcp.call("search_recipes", **arguments)
        times.append(time.perf_counter() - started)
        assert not result.is_error
    median_ms = statistics.median(times) * 1000
    print(f"median search_recipes time: {median_ms:.0f} ms")
    assert median_ms < S.SEARCH_TOOL_TARGET_MS
