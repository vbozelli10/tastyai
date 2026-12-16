"""Group 8: USDA reference data, ingredient parsing, grams and nutrition."""

import polars as pl
import pytest

from tastyai.data.enrich import nutrition, usda
from tastyai.data.enrich.nutrition import GramConverter, ParsedLine

SUGAR = 169655  # "Sugars, granulated" (SR Legacy)
BUTTER = 173410  # "Butter, salted"


# ---------------------------------------------------------------- 8.1 reference tables


def test_usda_reference_tables_load():
    foods = usda.load_foods()
    portions = usda.load_portions()
    assert {"fdc_id", "description", "kcal", "protein_g", "fat_g", "carbs_g"} <= set(foods.columns)
    assert {"fdc_id", "amount", "unit", "gram_weight"} <= set(portions.columns)
    assert foods.height > 5000 and portions.height > 5000
    assert foods.filter(pl.col("fdc_id") == SUGAR)["carbs_g"].item() == pytest.approx(99.98)


# ---------------------------------------------------------------- 8.2 parsing


def test_parse_brown_sugar_line():
    p = nutrition.parse_line("1 c. firmly packed brown sugar")
    assert (p.quantity, p.unit, p.name) == (1.0, "cup", "brown sugar")


def test_parse_package_with_size():
    p = nutrition.parse_line("2 (16 oz.) pkg. frozen corn")
    assert (p.quantity, p.unit, p.multiplier) == (16.0, "ounce", 2.0)


# ---------------------------------------------------------------- 8.5 grams


def test_one_cup_sugar_is_about_200_g():
    assert GramConverter().grams(SUGAR, 1.0, "cup") == pytest.approx(200, rel=0.05)


def test_mass_units_convert_directly():
    conv = GramConverter()
    assert conv.grams(BUTTER, 1.0, "pound") == pytest.approx(453.6, rel=0.01)
    assert conv.grams(BUTTER, 2.0, "ounce", multiplier=2.0) == pytest.approx(113.4, rel=0.01)
    assert conv.grams(BUTTER, None, "") == 0.0  # "to taste"


# ---------------------------------------------------------------- 8.6 nutrition per recipe


def _lines(names):
    return [ParsedLine(n, 1.0, "cup", 1.0, "") for n in names]


def test_most_ingredients_unmatched_means_unknown():
    foods = {SUGAR: {"kcal": 387.0, "protein_g": 0.0, "carbs_g": 99.98, "fat_g": 0.0}}
    mapping = {"sugar": SUGAR}
    lines = _lines(["sugar", "sugar", "unobtainium", "dragon fruit jam", "moon dust", "star anise oil"])
    n = nutrition.recipe_nutrition(lines, mapping, foods, GramConverter())
    assert n.matched_share == pytest.approx(2 / 6)
    assert not n.known
    assert nutrition.per_serving(n, 4) == {"nutrition_known": False, "kcal": None, "protein_g": None, "carbs_g": None, "fat_g": None}


def test_known_nutrition_divides_by_servings():
    foods = {SUGAR: {"kcal": 387.0, "protein_g": 0.0, "carbs_g": 99.98, "fat_g": 0.0}}
    n = nutrition.recipe_nutrition(_lines(["sugar"]), {"sugar": SUGAR}, foods, GramConverter())
    per = nutrition.per_serving(n, 4)
    assert per["nutrition_known"] and per["carbs_g"] == pytest.approx(200 * 0.9998 / 4, rel=0.05)


def test_lookup_keys_fall_back_to_shorter_names():
    keys = usda.lookup_keys("pkg. frozen chopped spinach")
    assert keys[0] == "frozen spinach" and "spinach" in keys
