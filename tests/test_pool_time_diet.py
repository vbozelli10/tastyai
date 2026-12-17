"""Groups 6, 7, 9: candidate pool, time and servings, diet flags."""

import polars as pl
import pytest

from tastyai.data import clean, dedupe, pool, read
from tastyai.data.enrich import diet, nutrition, timing

# ---------------------------------------------------------------- 6.1 keyword guesses


def test_keyword_guesses():
    df = pl.DataFrame(
        {
            "title": ["Zucchini Lasagna", "No-Bake Nut Cookies"],
            "NER": [["zucchini", "ricotta", "mozzarella"], ["brown sugar", "milk", "nuts"]],
        }
    )
    out = pool.add_keyword_guesses(df)
    assert out["cuisine_guess"].to_list()[0] == "italian"
    assert out["meal_guess"].to_list()[1] == "dessert"


def test_cuisine_words_inside_other_phrases_do_not_count():
    df = pl.DataFrame(
        {
            "title": ["Fruit Pizza", "Roasted Spaghetti Squash", "French Toast", "Greek Yogurt Smoothie"],
            "NER": [["sugar cookie", "cream cheese"], ["spaghetti squash", "kale"], ["bread", "eggs"], ["greek yogurt", "blueberries"]],
        }
    )
    assert pool.add_keyword_guesses(df)["cuisine_guess"].to_list() == ["other"] * 4


# ---------------------------------------------------------------- 6.2 same pool every run


def test_pool_is_identical_across_runs(fixture_paths):
    read.run(fixture_paths)
    clean.run(fixture_paths)
    dedupe.run(fixture_paths)
    df = pool.add_keyword_guesses(pl.read_parquet(fixture_paths.stage_output("dedupe")))
    first = pool.select_pool(df, size=300, seed=7)["id"].to_list()
    second = pool.select_pool(df.sample(fraction=1.0, shuffle=True, seed=1), size=300, seed=7)["id"].to_list()
    assert len(first) == 300 and first == second


# ---------------------------------------------------------------- 7.1 durations


def test_several_stated_durations():
    assert timing.total_minutes(["Bake 30 minutes.", "Simmer 10 minutes."], 6) >= 40


def test_duration_in_hours():
    assert timing.total_minutes(["Cover and cook on low for 4 hours."], 4) >= 240


def test_ranges_overnight_and_parallel_steps():
    assert timing.cooking_minutes(["Bake 10-15 minutes."]) == 15
    assert timing.cooking_minutes(["Chill overnight."]) == 480
    assert timing.cooking_minutes(["Bake 20 minutes.", "Meanwhile, boil pasta 8 minutes."]) == 20


# ---------------------------------------------------------------- 7.2 every pool recipe has a positive total


@pytest.mark.full_data
def test_every_pool_recipe_has_positive_total(full_paths):
    df = pl.read_parquet(full_paths.stage_output("enriched"))
    known = df.filter(pl.col("time_known"))
    assert known["total_minutes"].null_count() == 0 and known["total_minutes"].min() > 0
    assert df.filter(~pl.col("time_known"))["total_minutes"].null_count() == df.height - known.height


# ---------------------------------------------------------------- 7.3 servings


def test_servings_stated():
    assert nutrition.estimate_servings(["Bake 25 minutes. Yields 6 servings."], None) == (6, "stated")


def test_servings_fallbacks_stay_in_range():
    n, source = nutrition.estimate_servings(["Bake 25 minutes."], 1650.0)
    assert source == "weight" and 1 <= n <= 12
    assert nutrition.estimate_servings(["Bake 25 minutes."], 99_000.0)[0] == 12
    assert nutrition.estimate_servings(["Bake 25 minutes."], None) == (4, "default")


# ---------------------------------------------------------------- 9.x diet flags


def test_low_carb_under_threshold():
    assert diet.is_low_carb(True, 12.0)


def test_low_carb_over_threshold():
    assert not diet.is_low_carb(True, 45.0)


def test_low_carb_unknown_nutrition():
    assert not diet.is_low_carb(False, None)


def test_meat_based_broth_not_vegetarian():
    assert not diet.is_vegetarian(["4 cups chicken broth", "2 carrots, sliced", "1 zucchini, diced"])
    assert diet.is_vegetarian(["4 cups vegetable broth", "2 carrots, sliced"])


def test_dairy_free():
    assert not diet.is_dairy_free(["2 Tbsp. butter", "1 cup flour"])
    assert diet.is_dairy_free(["1 cup almond milk", "2 Tbsp. peanut butter"])
