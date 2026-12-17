"""Group 12: search index (spec recipe-search). Needs `tastyai-data run all`."""

import statistics
import time

import polars as pl
import pytest

from tastyai.data import settings as S
from tastyai.data.search import RESULT_FIELDS, Filters

pytestmark = [pytest.mark.full_data, pytest.mark.slow]


def _italian_in_top5(results):
    return sum(r["cuisine"] == "italian" for r in results[:5])


# ---------------------------------------------------------------- 12.1 / 12.2


def test_vectors_have_1024_dimensions():
    from tastyai.data.embedding import embed

    assert embed(["low-carb Italian dinner"]).shape == (1, S.EMBEDDING_DIM)


def test_point_count_equals_catalog(full_paths, recipe_search):
    count = recipe_search.client.count(S.COLLECTION_NAME, exact=True).count
    assert count == pl.read_parquet(full_paths.catalog).height


# ---------------------------------------------------------------- 12.3 search by meaning


def test_english_query(recipe_search):
    assert _italian_in_top5(recipe_search.search("low-carb Italian dinner")) >= 3


def test_spanish_query_against_english_catalog(recipe_search):
    assert _italian_in_top5(recipe_search.search("cena italiana baja en carbohidratos")) >= 3


# ---------------------------------------------------------------- 12.4 hard filters, empty result, limit


def test_maximum_time(recipe_search):
    results = recipe_search.search("slow braised beef stew", Filters(max_total_minutes=30))
    assert results and all(r["time_known"] and r["total_minutes"] <= 30 for r in results)


def test_diet_flag(recipe_search):
    results = recipe_search.search("chocolate cake", Filters(low_carb=True))
    assert results and all(r["low_carb"] for r in results)


def test_impossible_filters(recipe_search):
    assert recipe_search.search("anything", Filters(low_carb=True, max_total_minutes=1)) == []


def test_limit_of_3(recipe_search):
    assert len(recipe_search.search("chicken", limit=3)) == 3
    assert len(recipe_search.search("chicken")) == S.DEFAULT_SEARCH_LIMIT


# ---------------------------------------------------------------- 12.5 comparison fields


def test_results_support_comparison(recipe_search):
    a, b = recipe_search.search("chicken cacciatore", limit=2)
    for r in (a, b):
        assert set(RESULT_FIELDS) | {"score"} <= set(r)
    for r in (a, b):  # a time in minutes exactly when the time is known
        assert isinstance(r["total_minutes"], int) if r["time_known"] else r["total_minutes"] is None
    if a["time_known"] and b["time_known"]:
        assert isinstance(a["total_minutes"] - b["total_minutes"], int)
    if a["nutrition_known"] and b["nutrition_known"]:
        assert isinstance(a["carbs_g"] - b["carbs_g"], float)


# ---------------------------------------------------------------- 12.6 get by id


def test_get_known_and_unknown_id(recipe_search, full_paths):
    some_id = pl.read_parquet(full_paths.catalog)["id"][0]
    record = recipe_search.get(some_id)
    assert record["id"] == some_id and record["ingredients"] and record["directions"]
    assert recipe_search.get("rnlg-999999999") is None
    assert recipe_search.get("not-an-id") is None


# ---------------------------------------------------------------- 12.7 latency


QUERIES = [
    "low-carb Italian dinner", "quick vegetarian lunch", "cena italiana baja en carbohidratos",
    "spicy chicken tacos", "chocolate dessert", "healthy breakfast", "salmon with lemon",
    "comida mexicana rápida", "soupe de légumes", "easy pasta for kids",
]


def test_median_search_time_under_300ms(recipe_search):
    recipe_search.search("warm-up")  # loads the model once
    times = []
    for i in range(50):
        t = time.perf_counter()
        recipe_search.search(QUERIES[i % len(QUERIES)], Filters(max_total_minutes=45) if i % 2 else None)
        times.append(time.perf_counter() - t)
    assert statistics.median(times) < 0.3
