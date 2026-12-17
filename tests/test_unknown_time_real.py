"""Change fix-unreliable-total-time, group 9: the rebuilt catalog and index.

Needs the full pipeline output (`tastyai-data run all`); skipped without it.
"""

import polars as pl
import pytest

from tastyai.data import settings as S
from tastyai.data.enrich import timing
from tastyai.data.search import Filters
from tastyai.data.select import demo_coverage

pytestmark = pytest.mark.full_data

# The two recipes the live demo conversation suggested as "something quicker" before this change.
LASAGNA_ID = "rnlg-94115"  # "Quick And Easy Lasagna": was 13 minutes; "Cook at 350° until ..." with no duration
ROAST_BEEF_ID = "rnlg-1597225"  # "Italian Roast Beef Sandwiches": was 9 minutes; "Cook at least l0 hours"
# Suggested first after the first rebuild: its directions are one note, "You will also need 1 cooking bag".
CHICKEN_ID = "rnlg-247273"  # "Italian Chicken": was 9 minutes


@pytest.fixture(scope="module")
def catalog(full_paths) -> pl.DataFrame:
    return pl.read_parquet(full_paths.catalog)


def test_the_two_recipes_from_the_live_run(catalog):
    by_id = {r["id"]: r for r in catalog.filter(pl.col("id").is_in([LASAGNA_ID, ROAST_BEEF_ID])).to_dicts()}
    lasagna, roast_beef = by_id[LASAGNA_ID], by_id[ROAST_BEEF_ID]
    assert lasagna["title"] == "Quick And Easy Lasagna"
    assert lasagna["time_known"] is False and lasagna["total_minutes"] is None
    assert lasagna["time_source"] == timing.NO_DURATION and "minutes" not in lasagna["description"]
    assert roast_beef["title"] == "Italian Roast Beef Sandwiches"
    assert roast_beef["time_known"] is True and roast_beef["total_minutes"] >= 600
    chicken = catalog.filter(pl.col("id") == CHICKEN_ID).to_dicts()[0]
    assert chicken["title"] == "Italian Chicken" and chicken["time_known"] is False and chicken["total_minutes"] is None


def test_no_main_dish_keeps_the_preparation_estimate(catalog):
    dinners = catalog.filter(pl.col("meal_type") == "dinner")
    assert dinners.filter(pl.col("time_source") == timing.PREPARATION).is_empty()
    incomplete = dinners.filter(pl.col("time_source") == timing.NO_COOKING)
    assert 0 < incomplete.height < 300 and not incomplete["time_known"].any()
    assert catalog.filter(pl.col("time_source") == timing.NO_COOKING).height == incomplete.height
    others = catalog.filter(pl.col("time_source") == timing.PREPARATION)
    assert others.height > 1000 and others["time_known"].all()  # dips, salads, drinks keep their estimate


def test_share_of_unknown_time(catalog):
    unknown = 1 - catalog["time_known"].mean()
    assert 0.10 <= unknown <= 0.20
    count = {source: n for source, n in catalog.group_by("time_source").len().iter_rows()}
    assert set(count) == set(timing.TIME_SOURCES)
    assert count[timing.NO_DURATION] > count[timing.NO_AMOUNT] > 0
    assert count[timing.STATED] > 0.7 * catalog.height
    print(f"\n[time] unknown {unknown:.1%}; {dict(sorted(count.items()))}")


def test_time_is_a_number_exactly_when_it_is_known(catalog):
    known, unknown = catalog.filter(pl.col("time_known")), catalog.filter(~pl.col("time_known"))
    assert known["total_minutes"].null_count() == 0 and known["total_minutes"].min() > 0
    assert unknown["total_minutes"].null_count() == unknown.height
    assert not unknown["description"].str.contains("ready in about").any()


def test_demo_coverage_counts_known_times_only(catalog):
    coverage = demo_coverage(catalog)
    dinners = catalog.filter(
        (pl.col("cuisine") == "italian") & (pl.col("meal_type") == "dinner") & pl.col("low_carb")
    )
    quick = dinners.filter(pl.col("time_known") & (pl.col("total_minutes") <= S.DEMO_QUICK_MAX_MINUTES))
    assert coverage["ok"] and coverage["italian_low_carb_dinners"] == dinners.height >= S.DEMO_MIN_ITALIAN_LOW_CARB_DINNERS
    assert coverage["of_which_quick"] == quick.height >= S.DEMO_MIN_QUICK
    print(f"\n[demo] low-carb Italian dinners {dinners.height}; at {S.DEMO_QUICK_MAX_MINUTES} min or less {quick.height}")


def test_a_quick_search_returns_known_times_only(recipe_search):
    results = recipe_search.search(
        "quick low-carb Italian dinner", Filters(max_total_minutes=20, low_carb=True), limit=25
    )
    assert len(results) == 25
    assert all(r["time_known"] is True and r["total_minutes"] <= 20 and r["low_carb"] for r in results)
    assert not {LASAGNA_ID, ROAST_BEEF_ID, CHICKEN_ID} & {r["id"] for r in results}


def test_the_lasagna_is_still_found_without_a_time_limit(recipe_search):
    results = recipe_search.search("quick and easy lasagna with ground beef and sour cream", limit=25)
    unknown = [r for r in results if not r["time_known"]]
    assert unknown and all(r["total_minutes"] is None for r in unknown)
    stored = recipe_search.get(LASAGNA_ID)
    assert stored["time_known"] is False and stored["total_minutes"] is None and stored["ingredients"]
