"""Pinned versions, thresholds and paths for the recipe data pipeline.

Every number here comes from openspec/changes/archive/2026-12-15-add-recipe-data-pipeline/design.md
(decision ids in comments). Changing one is a design change: update design.md too.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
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
VAGUE_MINUTES = 5  # "a few minutes", "several minutes" (fix-unreliable-total-time D3)
# A recipe of these meal types whose directions cook nothing has incomplete directions (same change, D2)
MAIN_DISH_MEAL_TYPES = ("dinner",)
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

# --- Conversation agents (change add-conversation-agents, design D11, D14) --
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
API_KEY_VAR = "OPENROUTER_API_KEY"
ORCHESTRATOR_MODEL_VAR = "TASTYAI_ORCHESTRATOR_MODEL"
SEARCH_MODEL_VAR = "TASTYAI_SEARCH_MODEL"
DEFAULT_ORCHESTRATOR_MODEL = "anthropic/claude-haiku-5.5"
DEFAULT_SEARCH_MODEL = "anthropic/claude-haiku-5.5"
MODEL_TEMPERATURE = 0.0
# Hidden reasoning counts as output: about 200 tokens per call, enough to cut a reply off at the
# output limit. The agents decide in explicit steps instead, so it is off.
MODEL_REASONING_ENABLED = False
MODEL_TIMEOUT_S = 60
ORCHESTRATOR_MAX_OUTPUT_TOKENS = 500
SEARCH_AGENT_MAX_OUTPUT_TOKENS = 500
SEARCH_AGENT_MAX_STEPS = 8  # one step = one decision by the model
ORCHESTRATOR_MAX_MODEL_CALLS = 3  # per message from the person
# Comparison questions (add-recipe-comparison, design D10). The recipe limits are the compare tool's own.
COMPARE_MIN_RECIPES = MIN_COMPARE_RECIPES
COMPARE_MAX_RECIPES = MAX_COMPARE_RECIPES
COMPARISON_MAX_MODEL_CALLS = 2
# The limit for "something quicker" when no suggestion has a known time (fix-unreliable-total-time D10)
QUICKER_DEFAULT_MAX_MINUTES = DEMO_QUICK_MAX_MINUTES
# Language detection (add-language-detection, design D2, D8)
DEFAULT_LANGUAGE = "en"  # the conversation language until a message shows another
TRANSLATION_MODEL_VAR = "TASTYAI_TRANSLATION_MODEL"  # optional: without it the orchestrator's model translates
TRANSLATION_MAX_OUTPUT_TOKENS = 3000  # a full recipe is longer than the orchestrator's 500
TRANSLATION_MAX_SOURCE_CHARS = 6000  # a longer reply is sent in English (13 full recipes of 30,000)
TRANSLATION_MAX_CALLS = 2  # per turn, every attempt counted
# After the last try, a translation with at most this share of its lines failing is sent with those
# lines in English; with more, the whole English reply is sent (fix-evaluation-findings D1).
TRANSLATION_MAX_ENGLISH_SHARE = Fraction(1, 3)
# A translated line equal to its English line, with this many words of its own, was left untranslated.
UNTRANSLATED_MIN_WORDS = 3
# The image of a chosen recipe (add-recipe-image, design D5, D6, D9, D13)
IMAGE_API_URL = f"{OPENROUTER_BASE_URL}/images"  # OpenRouter's image API; not the chat API
IMAGE_MODEL_VAR = "TASTYAI_IMAGE_MODEL"  # optional: without it the default image model is used
DEFAULT_IMAGE_MODEL = "black-forest-labs/flux-3-image-klein"  # the cheapest that takes a size and a format
IMAGE_RESOLUTION = "768"  # the smallest size the default model offers
IMAGE_ASPECT_RATIO = "4:3"
IMAGE_FORMAT = "png"
IMAGE_MAX_REQUESTS = 2  # for one image, every attempt counted
IMAGE_DEADLINE_S = 60  # all the work for one image
IMAGE_MIN_SIDE_PX = 512  # a smaller picture is not accepted
IMAGE_TITLE_MAX_CHARS = 80
IMAGE_MAX_INGREDIENTS = 8
IMAGE_INGREDIENT_MAX_CHARS = 40
# Memory across sessions (add-session-memory, design D4, D5, D14)
MEMORY_FILE_VERSION = 1  # written into the file; a file with a higher number is not used
MEMORY_DEFAULT_USER = "default"  # the person, when the command is given no name
MEMORY_NAME_MAX_CHARS = 40
MEMORY_MAX_CHOSEN = 10  # recipes chosen, kept for one person
MEMORY_CHOSEN_SHOWN = 5  # of those, how many the model is told about
MEMORY_MAX_SESSIONS = 5  # session records kept for one person
MEMORY_MAX_AVOID = 20  # ingredients to avoid kept for one person
MEMORY_DESCRIPTION_MAX_CHARS = 80  # the words kept about a session
MEMORY_LOCK_TIMEOUT_S = 2  # how long a save waits for a file another program holds
# Tracing (add-tracing, design D8, D9, D10, D12, D15). The three LangFuse names are the ones its package reads.
TRACE_PUBLIC_KEY_VAR = "LANGFUSE_PUBLIC_KEY"
TRACE_SECRET_KEY_VAR = "LANGFUSE_SECRET_KEY"
TRACE_BASE_URL_VAR = "LANGFUSE_BASE_URL"  # optional: without it the package uses the EU service
TRACE_CONTENT_VAR = "TASTYAI_TRACE_CONTENT"  # optional: "off" leaves the texts and the person's name out
TRACE_CHECK_TIMEOUT_S = 5  # how long a session waits for the tracing service to accept the keys
TRACE_SEND_TIMEOUT_S = 10  # how long the end of a conversation waits for traces still to be sent
TRACE_MAX_TEXT_CHARS = 20_000  # a longer text is cut
TRACE_CUT_MARK = " [cut]"
TRACE_TAG = "tastyai"  # on every trace
# Evaluation (add-evaluation-suite, design D3, D8, D10, D13, D14)
JUDGE_MODEL_VAR = "TASTYAI_JUDGE_MODEL"  # optional: without it the default judge is used
DEFAULT_JUDGE_MODEL = "openai/gpt-6-luna"  # another family than the assistant's, at the same price
JUDGE_TEMPERATURE = 0.0
JUDGE_MAX_OUTPUT_TOKENS = 900
JUDGE_EARLIER_TURN_CHARS = 1500  # each earlier message and reply the judge is shown is cut to this
JUDGE_CRITERIA = ("relevance", "faithfulness", "language", "conversation")
EVAL_MAX_COST_USD = 0.75  # a run starts no case once it has spent this
EVAL_CATALOG_MAX_ROWS = 600
EVAL_IDS_PER_SEARCH = 25  # the best ids kept for each search message of a case
EVAL_CATALOG_SEED = 42  # the distractors
CALIBRATION_EXAMPLES = 16
CALIBRATION_MIN_IN_BAND = 14  # of 16: fewer, and the judge is not trusted
JUDGE_MAX_MISSING_SHARE = 0.1  # more judgements missing than this, and the judge decides nothing
REGRESSION_EXPECT_POINTS = 10.0  # the pass rate of the expected behaviour may drop this many points
REGRESSION_JUDGE_DROP = 0.3  # the mean of a criterion may drop this much
REGRESSION_COST_RISE = 0.25  # the cost may rise this share
LANGUAGE_MIN_WORDS = 8  # a shorter reply, once titles and ingredients are taken out, is not guessed
EVAL_ENVIRONMENT = "evaluation"  # the environment of the traces of an evaluation, in LangFuse
EVAL_TRACE_TAG = "eval"
EVALS_DIR = PROJECT_ROOT / "evals"  # the cases, the calibration examples, the evaluation catalog and the baseline (in git)
DEFAULT_RECIPES_WANTED = 3
MIN_RECIPES_WANTED = 1
MAX_RECIPES_WANTED = 5
MESSAGE_WINDOW = 12  # most recent messages the orchestrator's model sees
MCP_START_TIMEOUT_S = 120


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

    @property
    def memory(self) -> Path:
        """What is remembered about each person between sessions (add-session-memory D5). Not in git."""
        return self.data_dir / "memory" / "memory.sqlite3"

    @property
    def images(self) -> Path:
        """One generated image per chosen recipe (add-recipe-image D7). Not in git."""
        return self.data_dir / "images"

    @property
    def evals(self) -> Path:
        """The index of the evaluation catalog and the reports of each run (add-evaluation-suite D3, D12). Not in git."""
        return self.data_dir / "evals"

    def stage_output(self, stage: str) -> Path:
        return self.interim / f"{stage}.parquet"
