"""Groups 10, 11 and 13: labels, description, final catalog, report, reproducibility."""

import polars as pl
import pytest

from tastyai.data import settings as S
from tastyai.data.enrich import describe, labels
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
    "id", "title", "ingredients", "directions", "link", "total_minutes", "servings", "cuisine", "cuisine_source",
    "meal_type", "low_carb", "vegetarian", "dairy_free", "description", "nutrition_known",
]


def _check_guaranteed_fields(catalog: pl.DataFrame):
    assert set(CATALOG_COLUMNS) <= set(catalog.columns)
    for col in REQUIRED:
        assert catalog[col].null_count() == 0, col
    for col in ("title", "link", "description", "cuisine", "meal_type"):
        assert (catalog[col].str.len_chars() > 0).all(), col
    assert (catalog["ingredients"].list.len() > 0).all() and (catalog["directions"].list.len() > 0).all()
    assert (catalog["total_minutes"] > 0).all() and (catalog["servings"] > 0).all()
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
def test_rerun_gives_identical_catalog(fixture_catalog_paths, tmp_path):
    from tastyai.data import clean, dedupe, pool, read, select
    from tastyai.data.enrich import stage as enrich
    from tests.conftest import make_fixture_paths

    second = make_fixture_paths(tmp_path)
    for stage in (read, clean, dedupe, pool, enrich, select):
        stage.run(second)
    first_df = pl.read_parquet(fixture_catalog_paths.catalog)
    second_df = pl.read_parquet(second.catalog)
    assert first_df.equals(second_df)
