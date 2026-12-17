"""Result checks of the search agent (design D8; tasks 6.x). Pure functions: no model, no index."""

from tastyai.agents.checks import (
    STEP_LIMIT_REASON,
    build_result,
    contains_ingredient,
    limit_excess,
    record_tool_result,
)
from tastyai.agents.records import SearchBrief
from tests.conftest import (
    MCP_ROWS,
    QUICK_ID,
    SLOW_ID,
    TIE_ID,
    TIMELESS_ID,
    TIMELESS_ROWS,
    TIMELESS_TOO_ID,
    UNKNOWN_ID,
)
from tests.scripted import run

QUICK, SLOW, UNKNOWN, TIE = MCP_ROWS
TIMELESS, TIMELESS_TOO = TIMELESS_ROWS  # the time of these two is unknown
SUMMARY_FIELDS = (
    "id", "title", "description", "cuisine", "meal_type", "time_known", "total_minutes", "servings", "nutrition_known",
    "kcal", "protein_g", "carbs_g", "fat_g", "low_carb", "vegetarian", "dairy_free",
)


def summary(row):
    """A recipe as search_recipes returns it: no ingredients or directions."""
    return {**{k: row[k] for k in SUMMARY_FIELDS}, "score": 0.5}


def ledger_of(*rows, full=False):
    ledger, searches = {}, []
    record_tool_result(ledger, searches, "search_recipes", {"recipes": [summary(r) for r in rows], "count": len(rows)})
    if full:
        for row in rows:
            record_tool_result(ledger, searches, "get_recipe", row)
    return ledger, searches


def result_for(brief, proposed, *rows, full=False, fetch=None):
    ledger, searches = ledger_of(*rows, full=full)
    return run(build_result(brief, proposed, ledger, searches, fetch))


def brief(**fields):
    return SearchBrief(description="italian dinner", **fields)


# ---------------------------------------------------------------- the record of tool results


def test_tool_results_are_recorded_by_id():
    ledger, searches = ledger_of(QUICK, SLOW)
    assert list(ledger) == [QUICK_ID, SLOW_ID] and searches == [[QUICK_ID, SLOW_ID]]
    record_tool_result(ledger, searches, "get_recipe", QUICK)
    assert ledger[QUICK_ID]["ingredients"] == QUICK["ingredients"]
    assert searches == [[QUICK_ID, SLOW_ID]]  # only searches are kept as searches


# ---------------------------------------------------------------- 6.1 only recipes the tools returned


def test_model_names_a_recipe_the_tools_did_not_return():
    result = result_for(brief(), [("rnlg-424242", "Sounds great."), (QUICK_ID, "Quick.")], QUICK, SLOW)
    assert [r.id for r in result.recipes] == [QUICK_ID]


def test_values_match_the_catalog():
    """Whatever the model says about a recipe, its values are the ones the tool returned."""
    result = result_for(brief(), [(SLOW_ID, "Takes 5 minutes and has 2 g of carbs.")], QUICK, SLOW)
    recipe = result.recipes[0]
    assert recipe.total_minutes == SLOW["total_minutes"] == 45
    assert recipe.carbs_g == SLOW["carbs_g"] == 60.0
    assert recipe.servings == SLOW["servings"] and recipe.low_carb is False


def test_a_repeated_id_is_returned_once():
    result = result_for(brief(), [(QUICK_ID, "a"), (QUICK_ID, "b")], QUICK)
    assert [r.id for r in result.recipes] == [QUICK_ID]


# ---------------------------------------------------------------- 6.2 restrictions and exclusions


def test_recipes_already_shown_are_left_out():
    result = result_for(brief(exclude_ids=[QUICK_ID]), [(QUICK_ID, "a"), (TIE_ID, "b")], QUICK, TIE)
    assert [r.id for r in result.recipes] == [TIE_ID]


def test_a_recipe_that_breaks_a_diet_flag_is_dropped():
    assert result_for(brief(vegetarian=True), [(QUICK_ID, "a")], QUICK).outcome == "nothing_found"
    assert result_for(brief(dairy_free=True), [(QUICK_ID, "a")], QUICK).recipes == []
    kept = result_for(brief(low_carb=True), [(SLOW_ID, "a"), (QUICK_ID, "b")], QUICK, SLOW)
    assert [r.id for r in kept.recipes] == [QUICK_ID]


# ---------------------------------------------------------------- 6.3 Ingredient to avoid


def test_ingredient_matching_singular_plural_and_case():
    mushrooms = {"ingredient_names": ["Mushrooms", "butter"], "ingredients": ["1 lb. mushrooms"]}
    one_mushroom = {"ingredient_names": ["mushroom"], "ingredients": ["1 large Mushroom, sliced"]}
    none = {"ingredient_names": ["chicken", "mushroomy sauce"], "ingredients": ["1 chicken"]}
    for word in ("mushroom", "mushrooms", "Mushrooms"):
        assert contains_ingredient(mushrooms, word) and contains_ingredient(one_mushroom, word)
        assert not contains_ingredient(none, word)
    assert contains_ingredient({"ingredient_names": ["cherry tomatoes"]}, "tomato")
    assert contains_ingredient({"ingredient_names": ["strawberries"]}, "strawberry")
    assert contains_ingredient({"ingredient_names": ["bell pepper"]}, "bell peppers")
    assert not contains_ingredient({"ingredient_names": ["peppermint"]}, "pepper")


def test_ingredient_to_avoid():
    with_mushrooms = {**SLOW, "ingredients": ["2 cups mushrooms", "1 lb. ziti"], "ingredient_names": ["mushrooms", "ziti"]}
    for word in ("mushroom", "mushrooms"):
        result = result_for(
            brief(avoid_ingredients=[word]), [(SLOW_ID, "a"), (QUICK_ID, "b")], QUICK, with_mushrooms, full=True
        )
        assert [r.id for r in result.recipes] == [QUICK_ID]


def test_ingredients_are_fetched_when_not_known_yet():
    fetched = []
    full = {QUICK_ID: QUICK, SLOW_ID: {**SLOW, "ingredient_names": ["mushrooms"], "ingredients": ["mushrooms"]}}

    async def fetch(recipe_id):
        fetched.append(recipe_id)
        return full[recipe_id]

    result = result_for(
        brief(avoid_ingredients=["mushrooms"]), [(SLOW_ID, "a"), (QUICK_ID, "b")], QUICK, SLOW, fetch=fetch
    )
    assert fetched == [SLOW_ID, QUICK_ID]
    assert [r.id for r in result.recipes] == [QUICK_ID]


def test_a_recipe_that_cannot_be_checked_is_left_out():
    """With an ingredient to avoid and no way to read the ingredients, nothing unchecked is returned."""
    result = result_for(brief(avoid_ingredients=["mushrooms"]), [(QUICK_ID, "a")], QUICK, fetch=None)
    assert result.recipes == []


# ---------------------------------------------------------------- 6.4 loosened limits


def test_nothing_within_the_time_limit():
    result = result_for(brief(max_total_minutes=10), [(QUICK_ID, "a"), (TIE_ID, "b")], QUICK, TIE)
    assert result.outcome == "found_loosened"
    assert [(item.limit, item.asked, item.used) for item in result.loosened] == [("max_total_minutes", 10, 20)]


def test_limits_met():
    result = result_for(brief(max_total_minutes=30, max_carbs_g=20), [(QUICK_ID, "a"), (TIE_ID, "b")], QUICK, TIE)
    assert result.outcome == "found" and result.loosened == []


def test_a_limit_is_loosened_only_when_no_recipe_meets_the_brief():
    """One recipe meets the limit, so the one that goes over it is not returned."""
    result = result_for(brief(max_total_minutes=30), [(SLOW_ID, "a"), (QUICK_ID, "b")], QUICK, SLOW)
    assert [r.id for r in result.recipes] == [QUICK_ID] and result.loosened == []


def test_unknown_nutrition_cannot_meet_a_nutrition_limit():
    assert limit_excess(UNKNOWN, brief(max_carbs_g=20)) == {"max_carbs_g": None}
    assert limit_excess(UNKNOWN, brief(max_total_minutes=30)) == {}
    result = result_for(brief(max_carbs_g=5), [(UNKNOWN_ID, "a"), (QUICK_ID, "b")], QUICK, UNKNOWN)
    assert [r.id for r in result.recipes] == [QUICK_ID]
    assert [(item.limit, item.asked, item.used) for item in result.loosened] == [("max_carbs_g", 5, 9)]


# ---------------------------------------------------------------- unknown time (fix-unreliable-total-time 7.x)


def test_unknown_time_cannot_meet_a_time_limit():
    assert limit_excess(TIMELESS, brief(max_total_minutes=30)) == {"max_total_minutes": None}
    assert limit_excess(TIMELESS, brief(max_total_minutes=10_000)) == {"max_total_minutes": None}
    assert limit_excess(TIMELESS, brief(max_carbs_g=100)) == {}  # its nutrition is known
    assert limit_excess({**QUICK, "time_known": False}, brief(max_total_minutes=30)) == {"max_total_minutes": None}


def test_the_model_proposes_a_recipe_with_unknown_time():
    """With a 30-minute limit, the result holds the 20-minute recipe only."""
    result = result_for(brief(max_total_minutes=30), [(TIMELESS_ID, "a"), (QUICK_ID, "b")], QUICK, TIMELESS)
    assert result.outcome == "found" and [r.id for r in result.recipes] == [QUICK_ID]
    assert result.loosened == []


def test_only_recipes_with_unknown_time_were_proposed():
    result = result_for(
        brief(max_total_minutes=30), [(TIMELESS_ID, "a"), (TIMELESS_TOO_ID, "b")], TIMELESS, TIMELESS_TOO
    )
    assert result.outcome == "nothing_found" and result.recipes == [] and result.loosened == []


def test_a_time_limit_is_not_loosened_to_fit_unknown_time():
    """Nothing meets 10 minutes: the limit is loosened to the 20-minute recipe, never to the one without a time."""
    result = result_for(brief(max_total_minutes=10), [(TIMELESS_ID, "a"), (QUICK_ID, "b")], QUICK, TIMELESS)
    assert [r.id for r in result.recipes] == [QUICK_ID]
    assert [(item.limit, item.asked, item.used) for item in result.loosened] == [("max_total_minutes", 10, 20)]


def test_no_time_limit_in_the_brief():
    result = result_for(brief(), [(TIMELESS_ID, "Rich and slow."), (QUICK_ID, "b")], QUICK, TIMELESS)
    assert result.outcome == "found" and [r.id for r in result.recipes] == [TIMELESS_ID, QUICK_ID]
    timeless = result.recipes[0]
    assert timeless.time_known is False and timeless.total_minutes is None and timeless.carbs_g == 55.0


def test_at_the_step_limit_unknown_time_does_not_meet_a_time_limit():
    ledger, searches = ledger_of(TIMELESS, SLOW, QUICK)
    result = run(build_result(brief(max_total_minutes=30), None, ledger, searches, None))
    assert [r.id for r in result.recipes] == [QUICK_ID]


# ---------------------------------------------------------------- 6.5 outcome and structure


def test_impossible_brief():
    result = result_for(brief(vegetarian=True, max_total_minutes=1), [], QUICK, SLOW)
    assert result.outcome == "nothing_found" and result.recipes == []
    nothing_valid = result_for(brief(vegetarian=True), [(QUICK_ID, "a"), (SLOW_ID, "b")], QUICK, SLOW)
    assert nothing_valid.outcome == "nothing_found" and nothing_valid.recipes == []  # not filled with recipes that break the brief


def test_reading_the_result():
    result = result_for(brief(), [(QUICK_ID, "Fast and low in carbs."), (SLOW_ID, "")], QUICK, SLOW)
    assert result.outcome == "found" and isinstance(result.loosened, list)
    assert [r.id for r in result.recipes] == [QUICK_ID, SLOW_ID]  # the model's order of preference
    assert result.recipes[0].reason == "Fast and low in carbs."
    assert all(r.reason for r in result.recipes)  # a missing reason gets a default
    for field in ("id", "title", "total_minutes", "servings", "kcal", "protein_g", "carbs_g", "fat_g",
                  "low_carb", "vegetarian", "dairy_free", "reason"):
        assert hasattr(result.recipes[0], field)


def test_at_most_the_number_wanted():
    result = result_for(brief(wanted=2), [(QUICK_ID, "a"), (TIE_ID, "b"), (SLOW_ID, "c")], QUICK, TIE, SLOW)
    assert [r.id for r in result.recipes] == [QUICK_ID, TIE_ID]


def test_at_the_step_limit_the_recipes_found_are_returned():
    """No proposal from the model: the recipes found that meet the brief, in the order of the last search."""
    ledger, searches = ledger_of(SLOW, UNKNOWN)
    record_tool_result(ledger, searches, "search_recipes", {"recipes": [summary(TIE), summary(QUICK)]})
    result = run(build_result(brief(low_carb=True), None, ledger, searches, None))
    assert [r.id for r in result.recipes] == [TIE_ID, QUICK_ID]
    assert result.recipes[0].reason == STEP_LIMIT_REASON
