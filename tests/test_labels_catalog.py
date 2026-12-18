"""Groups 10, 11 and 13: labels, description, final catalog, report, reproducibility."""

import polars as pl
import pytest

from tastyai.data import settings as S
from tastyai.data.enrich import describe, labels, timing
from tastyai.data.select import CATALOG_COLUMNS, demo_coverage

# ---------------------------------------------------------------- 10.1 labels


@pytest.mark.slow
def test_clear_italian_recipe_is_labeled_italian():
    from tastyai.data.embedding import embed

    df = pl.DataFrame(
        {
            "title": ["Chicken Saltimbocca", "Beef Tacos"],
            "NER": [["chicken breasts", "prosciutto", "sage", "parmesan", "white wine"],
                    ["ground beef", "taco seasoning", "tortillas", "salsa", "cheddar"]],
        }
    )
    out = labels.label_recipes(df, embed)
    assert out["cuisine"].to_list() == ["italian", "mexican"]
    assert out["meal_type"].to_list() == ["dinner", "dinner"]


@pytest.mark.slow
def test_no_clear_cuisine_defaults_to_american():
    from tastyai.data.embedding import embed

    df = pl.DataFrame(
        {
            "title": ["Microwave Caramel Popcorn", "Fruit Pizza", "Roasted Spaghetti Squash"],
            "NER": [["popcorn", "brown sugar", "margarine", "corn syrup"],
                    ["sugar cookie", "cream cheese", "pineapple", "strawberries"],
                    ["spaghetti squash", "olive oil", "salt", "kale"]],
        }
    )
    out = labels.label_recipes(df, embed)
    assert out["cuisine"].to_list() == ["american"] * 3
    assert out["cuisine_source"].to_list() == ["default"] * 3


def test_default_cuisine_is_not_stated_in_description():
    assert describe.describe("other", "dessert", ["popcorn"], ["Mix."], 5).startswith("Dessert made with popcorn")


# ---------------------------------------------------------------- 10.4 description


def test_slow_cooker_description():
    text = describe.describe(
        "american", "dinner", ["beef chuck roast", "potatoes", "carrots", "salt"],
        ["Place everything in a slow cooker.", "Cover and cook on low for 4 hours."], 255,
    )
    assert "slow cooker" in text
    assert text == "American main dish made with beef chuck roast, potatoes and carrots, cooked in a slow cooker, ready in about 255 minutes."


def test_other_cuisine_left_out_of_description():
    assert describe.describe("other", "salad", ["lettuce"], ["Toss."], 5).startswith("Salad made with lettuce")


# ---------------------------------------------------------------- 11.1 demo coverage


@pytest.mark.full_data
def test_demo_coverage_check(full_paths):
    catalog = pl.read_parquet(full_paths.catalog)
    coverage = demo_coverage(catalog)
    assert coverage["italian_low_carb_dinners"] >= S.DEMO_MIN_ITALIAN_LOW_CARB_DINNERS
    assert coverage["of_which_quick"] >= S.DEMO_MIN_QUICK


# ---------------------------------------------------------------- 11.2 guaranteed fields


REQUIRED = [
    "id", "title", "ingredients", "directions", "link", "time_known", "time_source", "servings", "cuisine",
    "cuisine_source", "meal_type", "low_carb", "vegetarian", "dairy_free", "description", "nutrition_known",
]


def _check_time_is_a_number_or_unknown(catalog: pl.DataFrame):
    """Scenario "Time is a number or unknown": minutes exactly when the time is known."""
    known, unknown = catalog.filter(pl.col("time_known")), catalog.filter(~pl.col("time_known"))
    assert known["total_minutes"].null_count() == 0 and (known["total_minutes"] > 0).all()
    assert unknown["total_minutes"].null_count() == unknown.height
    assert set(known["time_source"]) <= {timing.STATED, timing.PREPARATION}
    assert set(unknown["time_source"]) <= {timing.NO_DURATION, timing.NO_AMOUNT, timing.NO_COOKING}
    # a main dish never keeps the preparation estimate (fix-unreliable-total-time 3.9)
    assert catalog.filter((pl.col("meal_type") == "dinner") & (pl.col("time_source") == timing.PREPARATION)).is_empty()
    assert not unknown["description"].str.contains("ready in about").any()
    assert known["description"].str.contains("ready in about").all()


def _check_guaranteed_fields(catalog: pl.DataFrame):
    assert set(CATALOG_COLUMNS) <= set(catalog.columns)
    for col in REQUIRED:
        assert catalog[col].null_count() == 0, col
    for col in ("title", "link", "description", "cuisine", "meal_type"):
        assert (catalog[col].str.len_chars() > 0).all(), col
    assert (catalog["ingredients"].list.len() > 0).all() and (catalog["directions"].list.len() > 0).all()
    assert (catalog["servings"] > 0).all()
    _check_time_is_a_number_or_unknown(catalog)
    known = catalog.filter(pl.col("nutrition_known"))
    for col in ("kcal", "protein_g", "carbs_g", "fat_g"):
        assert known[col].null_count() == 0, col
        assert catalog.filter(~pl.col("nutrition_known"))[col].null_count() == catalog.height - known.height


@pytest.mark.full_data
def test_any_catalog_recipe_has_every_field(full_paths):
    catalog = pl.read_parquet(full_paths.catalog)
    assert catalog.height == S.CATALOG_SIZE
    _check_guaranteed_fields(catalog)


# ---------------------------------------------------------------- fixture run: 4.x end to end, 13.1, 13.2


@pytest.mark.slow
def test_fixture_catalog_scenarios(fixture_catalog_paths):
    catalog = pl.read_parquet(fixture_catalog_paths.catalog)
    _check_guaranteed_fields(catalog)
    by_id = {r["id"]: r for r in catalog.iter_rows(named=True)}
    assert "rnlg-9000001" not in by_id and "rnlg-9000002" not in by_id  # excluded
    assert "rnlg-9000003" in by_id  # single long step kept
    assert by_id["rnlg-9000004"]["title"] == "Jewell Ball's Chicken"
    assert "1 small onion, cut into thin wedges" in by_id["rnlg-9000005"]["ingredients"]
    assert "1 pound sausage" in by_id["rnlg-9000006"]["ingredients"]
    assert "Stand peppers in 2-qt. baking dish." in by_id["rnlg-9000007"]["directions"]
    assert sum(r["title"] == "Chicken Cacciatore Macaroni" for r in by_id.values()) == 1
    assert sum(r["title"] == "Chicken Cacciatore" for r in by_id.values()) == 2
    assert by_id["rnlg-9000012"]["vegetarian"] is False
    assert by_id["rnlg-9000012"]["total_minutes"] >= 40
    assert by_id["rnlg-9000013"]["total_minutes"] >= 240
    assert "slow cooker" in by_id["rnlg-9000013"]["description"]
    assert by_id["rnlg-9000015"]["servings"] == 6


@pytest.mark.slow
def test_report_after_a_run(fixture_catalog_paths):
    text = fixture_catalog_paths.report.read_text()
    for step in ("Read", "Filtering", "Deduplication", "Subset selection"):
        assert f"| {step}" in text
    assert "Nutrition per serving" in text and "%" in text


@pytest.mark.slow
def test_report_lists_the_share_of_known_time(fixture_catalog_paths):
    """Scenario "Share of known time" (fix-unreliable-total-time 4.6)."""
    catalog = pl.read_parquet(fixture_catalog_paths.catalog)
    line = next(l for l in fixture_catalog_paths.report.read_text().splitlines() if l.startswith("| Estimated total time"))
    share = catalog["time_known"].mean()
    assert 0 < share < 1  # the fixture holds both kinds
    assert f"| {share * 100:.1f}% |" in line
    count = {source: n for source, n in catalog.group_by("time_source").len().iter_rows()}
    assert count[timing.NO_DURATION] > 0
    assert f"unknown for {count[timing.NO_DURATION]:,} that cook or wait without a duration" in line
    assert f"for {count.get(timing.NO_AMOUNT, 0):,} with a duration without an amount" in line
    assert f"for {count.get(timing.NO_COOKING, 0):,} main dishes whose directions cook nothing" in line


@pytest.mark.slow
def test_rerun_gives_identical_catalog(fixture_catalog_paths, tmp_path):
    from tastyai.data import clean, dedupe, pool, read, select
    from tastyai.data.enrich import stage as enrich
    from tests.conftest import make_fixture_paths

    second = make_fixture_paths(tmp_path)
    for stage in (read, clean, dedupe, pool, enrich, select):
        stage.run(second)
    first_df = pl.read_parquet(fixture_catalog_paths.catalog)
    second_df = pl.read_parquet(second.catalog)
    assert first_df.equals(second_df), catalog_difference(first_df, second_df)


def catalog_difference(first: pl.DataFrame, second: pl.DataFrame, show: int = 3) -> str:
    """What differs between two catalogs: the columns, how many recipes, and a few values."""
    if first.shape != second.shape or first.columns != second.columns:
        return f"shapes {first.shape} and {second.shape}, columns {first.columns} and {second.columns}"
    if first["id"].to_list() != second["id"].to_list():
        only = sorted(set(first["id"]) ^ set(second["id"]))
        return f"the recipes differ: {only[:10]}" if only else "the same recipes in another order"
    notes = []
    for column in first.columns:
        a, b = first[column].to_list(), second[column].to_list()
        rows = [i for i, (x, y) in enumerate(zip(a, b, strict=True)) if x != y]
        if rows:
            values = [(first["id"][i], first["title"][i], a[i], b[i]) for i in rows[:show]]
            notes.append(f"{column}: {len(rows)} recipes differ, e.g. {values}")
    return "; ".join(notes) or "equals() is False, but no value differs"
