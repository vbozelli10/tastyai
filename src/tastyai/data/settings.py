"""Pinned versions, thresholds and paths for the recipe data pipeline.

Every number here comes from openspec/changes/archive/2026-12-15-add-recipe-data-pipeline/design.md
(decision ids in comments). Changing one is a design change: update design.md too.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
RESOURCES_DIR = Path(__file__).resolve().parent / "resources"

# --- Pinned sources (D15) -------------------------------------------------
DATASET_REPO = "Mahimas/recipenlg"
DATASET_COMMIT = "38412addeaba309879c96f3129c47cb2f3d53791"
DATASET_URL = (
    f"https://huggingface.co/datasets/{DATASET_REPO}/resolve/{DATASET_COMMIT}/RecipeNLG.csv"
)
RAW_ROW_COUNT = 2_231_142

EMBEDDING_MODEL = "BAAI/bge-m3"
EMBEDDING_MODEL_REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
EMBEDDING_DIM = 1024

USDA_SR_LEGACY_URL = (
    "https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_sr_legacy_food_csv_2018-04.zip"
)
USDA_FOUNDATION_URL = (
    "https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_foundation_food_csv_2026-10-29.zip"
)

RANDOM_SEED = 20261213

# --- Cleaning (D4) --------------------------------------------------------
MIN_INGREDIENTS = 3
MIN_DIRECTIONS_CHARS = 50
MAX_INGREDIENTS = 60
MAX_DIRECTIONS_CHARS = 10_000

# --- Selection (D6) -------------------------------------------------------
POOL_SIZE = 60_000
CATALOG_SIZE = 30_000

# --- Time (D7) ------------------------------------------------------------
OVERNIGHT_MINUTES = 480
PREP_BASE_MINUTES = 5
PREP_PER_INGREDIENT_MINUTES = 1
PREP_MAX_MINUTES = 30

# --- Servings (D8) --------------------------------------------------------
GRAMS_PER_SERVING = 400
MIN_SERVINGS = 1
MAX_SERVINGS = 12
DEFAULT_SERVINGS = 4

# --- Nutrition (D9) -------------------------------------------------------
USDA_MAP_SIZE = 1_500
USDA_MAP_REVIEW_SIZE = 200
NUTRITION_MIN_MATCH_SHARE = 0.70

# --- Diet flags (D10) -----------------------------------------------------
LOW_CARB_MAX_CARBS_G = 20.0

# --- Demo coverage (spec: "Catalog covers the demo scenario") --------------
DEMO_MIN_ITALIAN_LOW_CARB_DINNERS = 20
DEMO_MIN_QUICK = 5
DEMO_QUICK_MAX_MINUTES = 30

# --- Search (spec: recipe-search) ----------------------------------------
DEFAULT_SEARCH_LIMIT = 10
COLLECTION_NAME = "recipes"

# --- Recipes MCP server (change add-recipes-mcp-server, design D8) --------
MCP_SERVER_NAME = "recipes"
MIN_SEARCH_LIMIT = 1
MAX_SEARCH_LIMIT = 25
MIN_COMPARE_RECIPES = 2
MAX_COMPARE_RECIPES = 5
SEARCH_TOOL_TARGET_MS = 500


@dataclass(frozen=True)
class Paths:
    """Where each stage reads and writes. Tests point `data_dir` at a temp folder."""

    data_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data")

    @property
    def raw_csv(self) -> Path:
        return self.data_dir / "raw" / "RecipeNLG.csv"

    @property
    def interim(self) -> Path:
        return self.data_dir / "interim"

    @property
    def stats(self) -> Path:
        return self.interim / "stats"

    @property
    def usda(self) -> Path:
        return self.data_dir / "usda"

    @property
    def catalog_dir(self) -> Path:
        return self.data_dir / "catalog"

    @property
    def catalog(self) -> Path:
        return self.catalog_dir / "recipes.parquet"

    @property
    def report(self) -> Path:
        return self.catalog_dir / "quality_report.md"

    @property
    def qdrant(self) -> Path:
        return self.data_dir / "index" / "qdrant"

    def stage_output(self, stage: str) -> Path:
        return self.interim / f"{stage}.parquet"
