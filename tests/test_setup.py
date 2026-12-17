"""Tasks 1.3, 1.4, 2.1, 2.2: settings, command line and the test fixture."""

import csv
import subprocess
import sys

import polars as pl

from tastyai.data import settings as S
from tastyai.data.cli import STAGE_NAMES
from tastyai.data.read import scan_raw
from tests.conftest import RAW_SAMPLE

EXPECTED_SETTINGS = {
    "DATASET_COMMIT": "38412addeaba309879c96f3129c47cb2f3d53791",
    "EMBEDDING_MODEL_REVISION": "5617a9f61b028005a4858fdac845db406aefb181",
    "RANDOM_SEED": 20261213,
    "MIN_INGREDIENTS": 3,
    "MIN_DIRECTIONS_CHARS": 50,
    "MAX_INGREDIENTS": 60,
    "MAX_DIRECTIONS_CHARS": 10_000,
    "POOL_SIZE": 60_000,
    "CATALOG_SIZE": 30_000,
    "OVERNIGHT_MINUTES": 480,
    "PREP_BASE_MINUTES": 5,
    "PREP_PER_INGREDIENT_MINUTES": 1,
    "PREP_MAX_MINUTES": 30,
    "GRAMS_PER_SERVING": 400,
    "MIN_SERVINGS": 1,
    "MAX_SERVINGS": 12,
    "DEFAULT_SERVINGS": 4,
    "USDA_MAP_SIZE": 1_500,
    "USDA_MAP_REVIEW_SIZE": 200,
    "NUTRITION_MIN_MATCH_SHARE": 0.70,
    "LOW_CARB_MAX_CARBS_G": 20.0,
    "DEMO_MIN_ITALIAN_LOW_CARB_DINNERS": 20,
    "DEMO_MIN_QUICK": 5,
    "DEMO_QUICK_MAX_MINUTES": 30,
    "DEFAULT_SEARCH_LIMIT": 10,
    "MIN_SEARCH_LIMIT": 1,
    "MAX_SEARCH_LIMIT": 25,
    "MIN_COMPARE_RECIPES": 2,
    "MAX_COMPARE_RECIPES": 5,
    "SEARCH_TOOL_TARGET_MS": 500,
    "SEARCH_AGENT_MAX_STEPS": 8,
    "ORCHESTRATOR_MAX_MODEL_CALLS": 3,
    "COMPARE_MIN_RECIPES": 2,
    "COMPARE_MAX_RECIPES": 5,
    "COMPARISON_MAX_MODEL_CALLS": 2,
    "DEFAULT_RECIPES_WANTED": 3,
    "MIN_RECIPES_WANTED": 1,
    "MAX_RECIPES_WANTED": 5,
    "MESSAGE_WINDOW": 12,
    "ORCHESTRATOR_MAX_OUTPUT_TOKENS": 500,
    "SEARCH_AGENT_MAX_OUTPUT_TOKENS": 500,
    "DEFAULT_ORCHESTRATOR_MODEL": "anthropic/claude-haiku-5.5",
    "DEFAULT_SEARCH_MODEL": "anthropic/claude-haiku-5.5",
    "MODEL_REASONING_ENABLED": False,
}


def test_settings_hold_design_values():
    for name, value in EXPECTED_SETTINGS.items():
        assert getattr(S, name) == value, name


def test_cli_help_lists_every_stage():
    out = subprocess.run(
        [sys.executable, "-m", "tastyai.data.cli", "run", "--help"], capture_output=True, text=True, check=True
    ).stdout
    for stage in STAGE_NAMES:
        assert stage in out


def test_fixture_has_raw_columns():
    with open(RAW_SAMPLE, newline="", encoding="utf-8") as f:
        header = next(csv.reader(f))
    assert header == ["", "title", "ingredients", "directions", "link", "source", "NER"]
    df = scan_raw(RAW_SAMPLE).collect()
    assert df.height == 1015  # 1,000 sampled rows + 15 hand-written scenario rows


def test_fixture_contains_every_scenario_row():
    df = scan_raw(RAW_SAMPLE).collect()
    ingredients = df.select(pl.col("ingredients").explode())["ingredients"].to_list()
    directions = df.select(pl.col("directions").explode())["directions"].to_list()
    titles = df["title"].to_list()
    assert any(len(x) == 2 for x in df["ingredients"].to_list())
    assert "" in titles
    assert "Jewell Ball'S Chicken  " in titles
    assert any("Safeway 1 lb For $1.49 thru 02/09" in x for x in ingredients)
    assert "1 pound" in ingredients and "sausage" in ingredients
    assert "Stand peppers in 2-qt." in directions and "baking dish." in directions
    assert titles.count("Chicken Cacciatore Macaroni") == 2
    assert titles.count("Chicken Cacciatore") == 2
