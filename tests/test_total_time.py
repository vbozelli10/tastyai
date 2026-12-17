"""Change fix-unreliable-total-time, groups 1 to 4: reading durations and marking time unknown."""

import polars as pl
import pytest

from tastyai.data import keywords as K
from tastyai.data import settings as S
from tastyai.data.enrich import describe, timing
from tastyai.data.select import CATALOG_COLUMNS, demo_coverage

# ---------------------------------------------------------------- 1. setup


def test_settings_for_time():
    assert S.VAGUE_MINUTES == 5
    assert S.QUICKER_DEFAULT_MAX_MINUTES == S.DEMO_QUICK_MAX_MINUTES == 30


@pytest.mark.parametrize("step", ["Bake until bubbly.", "Chill before serving.", "Brown the beef.", "Heat to 350°."])
def test_cooking_and_waiting_words_are_found(step):
    assert timing.cooks_or_waits([step])


@pytest.mark.parametrize(
    "step",
    ["Add the cooked chicken.", "Mix in the brown sugar.", "Serve over baked potatoes.", "Top with chilled cream.",
     "Stir in the brown rice.", "Mix all ingredients together and serve."],
)  # fmt: skip
def test_ingredients_are_not_cooking(step):
    assert not timing.cooks_or_waits([step])


def test_word_lists_hold_verb_forms_only():
    words = set(K.COOKING_TERMS + K.WAITING_TERMS)
    assert {"bake", "simmer", "chill", "marinate"} <= words
    assert not words & {"cooked", "baked", "fried", "chilled", "brown"}


# ---------------------------------------------------------------- 2. reading durations


def test_several_stated_durations_and_hours_are_still_read():
    assert timing.total_minutes(["Bake 30 minutes.", "Simmer 10 minutes."], 6) >= 40
    assert timing.total_minutes(["Cover and cook on low for 4 hours."], 4) >= 240


def test_duration_without_a_digit():
    assert timing.total_minutes(["Bake at 350 degrees for an hour."], 5) >= 60
    assert timing.cooking_minutes(["Bake at 350 degrees for an hour."]) == 60
    assert timing.cooking_minutes(["Chill for half an hour."]) == 30
    assert timing.cooking_minutes(["Let rise a half hour."]) == 30
    assert timing.cooking_minutes(["Cook another hour."]) == 60
    assert timing.cooking_minutes(["Simmer an hour and a half."]) == 90


def test_a_word_between_the_number_and_the_unit():
    assert timing.total_minutes(["Bake 30 minutes.", "Uncover and bake 15 more minutes."], 5) >= 45
    assert timing.cooking_minutes(["Bake 30 minutes.", "Uncover and bake 15 more minutes."]) == 45
    assert timing.cooking_minutes(["Bake 1 full hour at 350."]) == 60


def test_a_digit_typed_as_a_letter():
    assert timing.total_minutes(["Cook at least l0 hours."], 5) >= 600
    assert timing.cooking_minutes(["Bake at 3OO degrees for 3O minutes."]) == 30
    assert timing.repair("Roll into a log.") == "Roll into a log."  # a word is left alone


def test_a_fraction_that_lost_its_space():
    assert 90 <= timing.total_minutes(["Simmer for about 11/2 hours."], 5) < 120
    assert timing.cooking_minutes(["Bake 1-1/2 hours."]) == 90
    assert timing.cooking_minutes(["Simmer 1 to 11/2 hours."]) == 90
    assert timing.cooking_minutes(["Bake 15/20 minutes."]) == 20
    assert timing.cooking_minutes(["Add 1/2 cup and cook 2 minutes."]) == 2  # a real fraction is left alone


def test_a_few_minutes():
    estimate = timing.estimate(["Saute the onion for a few minutes."], 3)
    assert estimate.known and estimate.source == timing.STATED
    assert timing.cooking_minutes(["Saute the onion for a few minutes."]) == S.VAGUE_MINUTES
    assert timing.cooking_minutes(["Cook several minutes, then a couple of minutes more."]) == 2 * S.VAGUE_MINUTES


def test_days_are_not_cooking_time():
    assert timing.total_minutes(["Bake 20 minutes.", "Keeps for up to 3 days."], 4) < 60
    assert timing.cooking_minutes(["Can be made 1 day ahead."]) == 0


def test_temperatures_and_quantities_are_not_durations():
    assert timing.cooking_minutes(["Heat the oven to 350 degrees.", "Add 2 cups of milk and 30 g of sugar."]) == 0
    assert timing.cooking_minutes(["Microwave 30 seconds."]) == 0.5


def test_ranges_overnight_and_parallel_steps_are_still_read():
    assert timing.cooking_minutes(["Bake 10-15 minutes."]) == 15
    assert timing.cooking_minutes(["Bake 10 to 15 minutes."]) == 15
    assert timing.cooking_minutes(["Chill overnight."]) == timing.cooking_minutes(["Chill over night."]) == 480
    assert timing.cooking_minutes(["Bake 20 minutes.", "Meanwhile, boil pasta 8 minutes."]) == 20


# ---------------------------------------------------------------- 3. marking time unknown


def test_cooking_with_no_duration():
    estimate = timing.estimate(["Layer the noodles and the sauce.", "Bake until bubbly."], 6)
    assert not estimate.known and estimate.minutes is None and estimate.source == timing.NO_DURATION


def test_waiting_with_no_duration():
    estimate = timing.estimate(["Mix all ingredients.", "Chill before serving."], 4)
    assert not estimate.known and estimate.source == timing.NO_DURATION


def test_duration_without_an_amount():
    estimate = timing.estimate(["Brown the beef for 5 minutes.", "Simmer several hours."], 5)
    assert not estimate.known and estimate.source == timing.NO_AMOUNT
    assert not timing.estimate(["Marinate a few hours or overnight.", "Grill 10 minutes."], 5).known


def test_nothing_to_cook():
    estimate = timing.estimate(["Mix all ingredients together and serve."], 4)
    assert estimate.known and estimate.source == timing.PREPARATION
    assert estimate.minutes == timing.prep_minutes(4) <= 30
    assert timing.estimate(["Mix."], 80).minutes == S.PREP_MAX_MINUTES == 30


def test_an_ingredient_that_was_cooked_before():
    estimate = timing.estimate(["Mix the cooked chicken with the brown sugar and the mayonnaise."], 4)
    assert estimate.known and estimate.source == timing.PREPARATION


def test_a_parallel_step_still_counts_as_a_stated_duration():
    estimate = timing.estimate(["Slice the bread.", "Meanwhile, boil the eggs 8 minutes."], 2)
    assert estimate.known and estimate.source == timing.STATED


def test_total_minutes_is_none_when_unknown():
    assert timing.total_minutes(["Bake until done."], 3) is None
    assert set(timing.TIME_SOURCES) == {"stated", "preparation", "no_duration", "no_amount", "no_cooking"}


def test_cookware_with_no_duration():
    estimate = timing.estimate(["Beat the eggs.", "Mix in the cheese and pour into a greased 9x13-inch pan."], 3)
    assert not estimate.known and estimate.source == timing.NO_DURATION
    for step in ("You will also need 1 cooking bag.", "Add to the boiling water.", "Place in a casserole.", "Use a skillet."):
        assert timing.cooks_or_waits([step]), step
    assert {"pan", "skillet", "cooking", "baking"} <= set(K.COOKWARE_TERMS)
    assert not timing.cooks_or_waits(["Add the cooked chicken and the baked beans."])  # still ingredients


INCOMPLETE = ["Beat 2 eggs and mix into cottage cheese.", "Set aside."]


def test_a_main_dish_with_nothing_to_cook():
    estimate = timing.estimate(INCOMPLETE, 5)
    assert estimate.known and estimate.source == timing.PREPARATION  # nothing in the text says otherwise
    as_dinner = timing.for_meal_type(estimate, "dinner")
    assert not as_dinner.known and as_dinner.minutes is None and as_dinner.source == timing.NO_COOKING
    assert S.MAIN_DISH_MEAL_TYPES == ("dinner",)


def test_a_salad_with_nothing_to_cook():
    estimate = timing.estimate(["Combine all ingredients and toss with the dressing."], 6)
    assert timing.for_meal_type(estimate, "salad") == estimate
    assert estimate.known and estimate.minutes == 11 and estimate.source == timing.PREPARATION
    for meal_type in ("drink", "sauce", "appetizer", "dessert", "side"):
        assert timing.for_meal_type(estimate, meal_type).known


def test_the_main_dish_rule_changes_nothing_else():
    stated = timing.estimate(["Bake 30 minutes."], 4)
    assert timing.for_meal_type(stated, "dinner") == stated
    unknown = timing.estimate(["Bake until done."], 4)
    assert timing.for_meal_type(unknown, "dinner") == unknown


def test_the_stage_applies_the_main_dish_rule_to_every_row():
    from tastyai.data.enrich.stage import main_dish_rule

    rows = [
        {"id": "a", "meal_type": "dinner", "time_known": True, "total_minutes": 9, "time_source": "preparation"},
        {"id": "b", "meal_type": "salad", "time_known": True, "total_minutes": 9, "time_source": "preparation"},
        {"id": "c", "meal_type": "dinner", "time_known": True, "total_minutes": 40, "time_source": "stated"},
        {"id": "d", "meal_type": "dinner", "time_known": False, "total_minutes": None, "time_source": "no_duration"},
    ]
    out = {r["id"]: r for r in main_dish_rule(pl.DataFrame(rows)).to_dicts()}
    assert (out["a"]["time_known"], out["a"]["total_minutes"], out["a"]["time_source"]) == (False, None, "no_cooking")
    for key in ("b", "c", "d"):
        assert out[key] == next(r for r in rows if r["id"] == key)
    for row in rows:  # the same answer as the function for one recipe
        one = timing.for_meal_type(timing.TimeEstimate(row["total_minutes"], row["time_source"]), row["meal_type"])
        assert (one.minutes, one.source) == (out[row["id"]]["total_minutes"], out[row["id"]]["time_source"])


# ---------------------------------------------------------------- 4. catalog fields and description


def test_catalog_columns_hold_the_time_marker():
    assert {"time_known", "total_minutes", "time_source"} <= set(CATALOG_COLUMNS)


def test_description_gives_a_time_only_when_it_is_known():
    args = ("italian", "dinner", ["chicken", "tomato sauce"], ["Bake until done."])
    assert describe.describe(*args, 45).endswith(", cooked in the oven, ready in about 45 minutes.")
    unknown = describe.describe(*args, None)
    assert unknown.endswith(", cooked in the oven.") and "minutes" not in unknown and "None" not in unknown


def _dinner(minutes, known=True):
    return {"cuisine": "italian", "meal_type": "dinner", "low_carb": True, "time_known": known, "total_minutes": minutes}


def test_demo_coverage_counts_only_known_time_as_quick():
    rows = [_dinner(20)] * 4 + [_dinner(None, known=False)] * 30
    coverage = demo_coverage(pl.DataFrame(rows, schema_overrides={"total_minutes": pl.Int64}))
    assert coverage["italian_low_carb_dinners"] == 34 and coverage["of_which_quick"] == 4 and coverage["ok"] is False
    enough = demo_coverage(pl.DataFrame(rows + [_dinner(30)], schema_overrides={"total_minutes": pl.Int64}))
    assert enough["of_which_quick"] == 5 and enough["ok"] is True
