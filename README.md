# TastyAI

TastyAI is an agentic meal-recommendation assistant, built as the final exercise of
"The Path to become an AI Engineer". It is developed spec-first with
[OpenSpec](https://github.com/Fission-AI/OpenSpec): each piece is specified, then built,
then archived.

## Status

| Piece | State |
|---|---|
| Recipe data pipeline (clean, enrich, select) | Done |
| Semantic search over a vector database | Done |
| Recipes MCP server (search, get, compare tools) | Done |
| Orchestrator and search agents | Not started |
| Language detection, comparison, recipe image, memory | Not started |
| Tracing and evaluation suite | Not started |
| Chat interface | Not started |

This README documents the two changes built so far: `add-recipe-data-pipeline`
(everything from the raw dataset to a searchable catalog of 30,000 recipes) and
`add-recipes-mcp-server` (that search offered to agents as tools).

## What the pipeline does

The source is the [RecipeNLG dataset](https://huggingface.co/datasets/Mahimas/recipenlg):
2,231,142 recipes in a 2.3 GB CSV with only a title, ingredients, directions, a link and
a list of ingredient names. It has no cooking time, servings, nutrition, cuisine or diet
information, and it is not clean.

The pipeline turns it into a catalog where every recipe has those fields, then indexes
the catalog for search. No LLM is used anywhere in it: every added field comes from
rules, a public nutrition database or a local embedding model, so the output is free to
produce and the same on every run.

| # | Stage | What it does | Recipes after | Time |
|---|---|---|---:|---:|
| 1 | `read` | Streams the CSV, decodes the list columns, assigns stable ids (`rnlg-<row>`) | 2,231,142 | 4 s |
| 2 | `clean` | Drops incomplete recipes; fixes titles, store ads, brand words and split lines | 2,173,785 | 5 s |
| 3 | `dedupe` | Keeps one copy of recipes with the same title and ingredient names | 2,092,975 | 5 s |
| 4 | `pool` | Picks a varied 60,000-recipe pool using cheap keyword guesses | 60,000 | 6 s |
| 5 | `enrich` | Adds time, servings, nutrition, diet flags, cuisine, meal type, description | 60,000 | 14 min |
| 6 | `select` | Picks the final catalog, balanced across cuisines and meal types | 30,000 | 1 s |
| 7 | `index` | Embeds each recipe and loads it into Qdrant | 30,000 | 10 min |
| 8 | `report` | Writes the data-quality report | | 1 s |

A full run takes about 25 minutes on an Apple Silicon laptop with 16 GB of memory. Only
the 60,000-recipe pool is enriched and only the 30,000-recipe catalog is embedded; the
dataset is never embedded as a whole.

### Cleaning

- **Excluded:** fewer than 3 or more than 60 ingredients, directions shorter than 50 or
  longer than 10,000 characters, or an empty title.
- **Titles:** trimmed, spaces collapsed, `Jewell Ball'S Chicken` → `Jewell Ball's Chicken`.
- **Store ads:** `1 small onion ... Safeway 1 lb For $1.49 thru 02/09` → `1 small onion ...`.
- **Brand words:** `1 env. KNOX Unflavored Gelatine` → `1 env. Unflavored Gelatine`
  (common abbreviations such as BBQ are kept).
- **Split lines:** `1 pound` + `sausage` → `1 pound sausage`;
  `Stand peppers in 2-qt.` + `baking dish.` → one step.

### Fields added to each recipe

| Field | How it is worked out |
|---|---|
| `total_minutes` | Durations stated in the directions (ranges use the upper end, "overnight" is 480) plus a preparation estimate of 5 minutes + 1 per ingredient, capped at 30. Steps starting "Meanwhile" are not added twice. |
| `servings`, `servings_source` | The number stated in the recipe; otherwise total weight ÷ 400 g, kept between 1 and 12; otherwise 4. The source says which (`stated`, `weight`, `default`). |
| `kcal`, `protein_g`, `carbs_g`, `fat_g` (per serving) | Each ingredient line is parsed into quantity, unit and name, matched to a USDA FoodData Central food, and converted to grams. |
| `nutrition_known` | False when fewer than 70% of a recipe's ingredients match a USDA food; the four nutrition fields are then empty rather than guessed. |
| `low_carb` | Known nutrition and at most 20 g of carbohydrates per serving. |
| `vegetarian`, `dairy_free` | Keyword rules over the ingredients (chicken broth is not vegetarian; almond milk and peanut butter are dairy-free). |
| `cuisine`, `cuisine_source` | Keyword rules combined with embedding similarity to a short description of each cuisine. Below the score threshold the cuisine is the default `american` and the source is `default`. |
| `meal_type` | Same method: dinner, side, dessert, sauce, salad, soup, bread, breakfast, appetizer, drink or other. |
| `description` | A template, for example "Italian main dish made with tomatoes, olive oil and garlic, cooked in a skillet, ready in about 12 minutes." |

The ingredient-to-USDA mapping covers the 1,500 most frequent ingredient names (85% of
all ingredient occurrences in the pool). It is stored in
`src/tastyai/data/resources/ingredient_usda_map.csv`; the top 200 rows were reviewed by
hand.

## Results

From `data/catalog/quality_report.md`, which is regenerated on every run:

- **Nutrition is known for 96.3%** of catalog recipes.
- **7,297 recipes are low-carb**, 14,652 vegetarian and 12,580 dairy-free.
- **2,640 Italian low-carb dinners**, 1,168 of them ready in 30 minutes or less. This
  is the scenario the demo uses, so the pipeline checks it on every run.
- **Label accuracy** against 100 recipes labeled by hand: cuisine 84%, meal type 72%.
  The cuisine rules were tuned on that same sample, so 84% is optimistic for other
  recipes.
- **Search takes a median of about 160 ms** per query, including embedding the query
  text. The target is 300 ms.

## Setup

Requirements: Python 3.12 and about 8 GB of free disk space. No Docker and no API keys
are needed for the pipeline.

```bash
python3.12 -m venv .venv
```

```bash
.venv/bin/pip install -e ".[dev]"
```

The ingredient parser needs one NLTK data file:

```bash
.venv/bin/python -m nltk.downloader -d .venv/nltk_data averaged_perceptron_tagger_eng
```

If that fails with a certificate error (common with python.org builds on macOS), run it
with `SSL_CERT_FILE=$(.venv/bin/python -m certifi)` in front.

Download the dataset (2.3 GB), pinned to a fixed version:

```bash
mkdir -p data/raw && curl -L -o data/raw/RecipeNLG.csv https://huggingface.co/datasets/Mahimas/recipenlg/resolve/38412addeaba309879c96f3129c47cb2f3d53791/RecipeNLG.csv
```

The embedding model `BAAI/bge-m3` (2.1 GB) downloads from Hugging Face the first time a
stage needs it. If that download stalls, set `HF_HUB_DISABLE_XET=1` and try again.

## Running the pipeline

Everything, in order:

```bash
.venv/bin/tastyai-data run all
```

One or more stages, for example after changing an enrichment rule:

```bash
.venv/bin/tastyai-data run enrich select index report
```

Each stage reads the previous stage's file from `data/interim/` and writes its own, so a
stage can be rerun without repeating the earlier ones.

| Command | Purpose |
|---|---|
| `tastyai-data run <stages>` | Run `read`, `clean`, `dedupe`, `pool`, `enrich`, `select`, `index`, `report`, or `all` |
| `tastyai-data build-usda-map` | Rebuild the ingredient-to-USDA mapping (rows marked `reviewed` are kept) |
| `tastyai-data download-usda` | Download USDA FoodData Central and rebuild the two reference tables |
| `tastyai-data export-label-sample` | Write 100 pool recipes to `tests/fixtures/labels.csv` for hand-labeling |
| `--data-dir <folder>` | Use another data folder (the tests use this with a temporary folder) |

Useful environment variables:

| Variable | Effect |
|---|---|
| `HF_HUB_OFFLINE=1` | Use the cached embedding model without contacting Hugging Face |
| `TASTYAI_EMBED_DEVICE=cpu` | Force the embedding model onto the CPU (default: Apple GPU when available) |

Outputs:

| Path | Contents | In git |
|---|---|---|
| `data/catalog/recipes.parquet` | The 30,000-recipe catalog | No |
| `data/catalog/quality_report.md` | The data-quality report | Yes |
| `data/index/qdrant/` | The Qdrant collection `recipes` (local mode, no server) | No |
| `data/interim/` | One file per stage, plus `stats/` with the counts for the report | No |

## Searching

Search ranks recipes by meaning and applies hard filters on time, nutrition and diet.
Cuisine is deliberately not a filter: the query text already carries it, and a wrong
cuisine label would wrongly hide a good result. The embedding model is multilingual, so
a Spanish query finds English recipes.

```python
from tastyai.data.search import Filters, RecipeSearch

search = RecipeSearch()  # open once and reuse

results = search.search(
    "low-carb Italian dinner",
    Filters(max_total_minutes=30, low_carb=True),
    limit=5,
)
for r in results:
    print(r["score"], r["title"], r["total_minutes"], r["carbs_g"])

recipe = search.get(results[0]["id"])  # the full record, or None for an unknown id
search.close()
```

- **Filters:** `max_total_minutes`, `max_carbs_g`, `max_kcal`, `low_carb`, `vegetarian`,
  `dairy_free`. Nutrition limits never match a recipe whose nutrition is unknown.
- **Each result has:** `id`, `title`, `description`, `cuisine`, `meal_type`,
  `total_minutes`, `servings`, `nutrition_known`, `kcal`, `protein_g`, `carbs_g`, `fat_g`,
  the three diet flags and `score`. That is enough to compare two recipes without another
  lookup.
- **No match** returns an empty list. The default limit is 10.

## Recipes MCP server

The agents don't import the search code. They call it as tools through a
[Model Context Protocol](https://modelcontextprotocol.io) server built with FastMCP.
One server process loads the embedding model and opens the index once, so no agent pays
that cost.

Start it (the application that hosts the agents normally does this itself):

```bash
.venv/bin/tastyai-mcp
```

It speaks MCP over standard input and output, takes about 10 seconds to start, and
accepts the same `--data-dir` option as `tastyai-data`. If the index has not been built
it exits with a message naming `tastyai-data run all`.

| Tool | Inputs | Returns |
|---|---|---|
| `search_recipes` | `query` (any language, required), `max_total_minutes`, `max_carbs_g`, `max_kcal`, `low_carb`, `vegetarian`, `dairy_free`, `limit` (1 to 25, default 10) | `recipes` (best match first, without ingredients and directions) and `count` |
| `get_recipe` | `recipe_id` | The complete record: ingredients, directions, source link, time, servings, nutrition, diet flags |
| `compare_recipes` | `recipe_ids` (2 to 5) | Each recipe's time, servings, nutrition and diet flags, plus `fastest_id`, `fewest_carbs_id` and `fewest_kcal_id` |

- **Results are structured:** every tool returns named fields, so an agent reads
  `total_minutes` as a number instead of parsing a sentence.
- **Nothing matched is not an error:** `search_recipes` returns an empty list with
  `count` 0, and the agent can loosen a limit and try again.
- **Mistakes get a message the agent can act on:** an unknown id ("Recipe rnlg-999 was
  not found"), a limit out of range ("limit must be between 1 and 25, got 500"), an empty
  query, or fewer than 2 ids to compare. The server keeps running after any of them.
- **Comparison rules:** ties go to the recipe given first; a recipe with unknown nutrition
  is left out of the two nutrition results; one unknown id cancels the whole comparison.
- **Unexpected failures** are logged to standard error and reach the agent only as a
  short generic error.

Two things to know when running it:

- **The index is locked while the server runs.** Qdrant's local mode allows one open
  connection, so `tastyai-data run index` (or `run all`) fails until the server is
  stopped, and only one server can run per data folder.
- **Standard output belongs to the protocol.** All logging goes to standard error.

Calling it from Python, for example in a test or a script:

```python
import asyncio
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

async def main():
    transport = StdioTransport(command=".venv/bin/tastyai-mcp", args=[])
    async with Client(transport, init_timeout=120) as client:
        result = await client.call_tool(
            "search_recipes",
            {"query": "cena italiana baja en carbohidratos", "max_total_minutes": 30, "low_carb": True},
        )
        for recipe in result.structured_content["recipes"]:
            print(recipe["title"], recipe["total_minutes"], recipe["carbs_g"])

asyncio.run(main())
```

## Tests

```bash
.venv/bin/pytest
```

There are 98 tests, one or more per scenario in the specs.

- **79 need no dataset.** The pipeline tests run on a small fixture: 1,000 sampled rows
  plus 15 hand-written rows that cover every cleaning scenario. They include a full
  pipeline run on the fixture and a check that two runs give an identical catalog. The
  MCP tool tests call the server through FastMCP's in-memory client against a small
  index built from the same fixture, and one test starts the real command as a child
  process and checks that only protocol messages reach standard output.
- **19 are marked `full_data`:** they check the real catalog and index (required fields,
  demo coverage, English and Spanish queries, filters, lookup by id, search time under
  300 ms), and the MCP server on the real index (started over stdio, Spanish query,
  median tool search time under 500 ms). They are skipped when `data/` has not been
  built.

To run only the tests that don't load the embedding model:

```bash
.venv/bin/pytest -m "not slow"
```

## Project layout

```
openspec/
  specs/                       Current specs: recipe-catalog, recipe-search, recipes-mcp
  changes/                     Changes in progress
  changes/archive/             Finished changes: proposal, design, tasks, specs
src/tastyai/recipes_mcp/
  server.py                    The MCP server and its three tools
  models.py                    The result records and the comparison rules
  __main__.py                  Startup: the tastyai-mcp command
src/tastyai/data/
  settings.py                  Pinned versions, thresholds and paths
  cli.py                       The tastyai-data command
  read.py clean.py dedupe.py   Stages 1-3
  pool.py keywords.py          Stage 4 and the keyword lists
  enrich/
    stage.py                   Stage 5: runs the modules below
    timing.py nutrition.py     Time, ingredient parsing, grams, servings, nutrition
    usda.py                    USDA reference tables and the ingredient mapping
    diet.py labels.py          Diet flags; cuisine and meal type
    describe.py                The description template
  select.py                    Stage 6
  embedding.py index.py        Stage 7: bge-m3 and the Qdrant collection
  search.py                    Search and lookup by id
  report.py                    Stage 8 and label accuracy
  resources/                   USDA tables and the ingredient mapping
tests/                         Tests and fixtures (sample rows, hand labels)
scripts/                       How the test fixture was built
data/                          Dataset and outputs (mostly not in git)
```

## How it was specified

Each change has its own folder under `openspec/changes/archive/`, holding its proposal,
its design decisions with the alternatives that were rejected, and its task list:

| Change | Design decisions | Tasks |
|---|---|---|
| `2026-12-15-add-recipe-data-pipeline` | D1 to D15 | 50 |
| `2026-12-16-add-recipes-mcp-server` | D1 to D10 | 34 |

The requirements and their scenarios live in `openspec/specs/`.

Every threshold in the code is a named constant in `src/tastyai/data/settings.py` that
points back to its design decision. The dataset commit, the embedding model revision,
the USDA release and the random seed are all pinned there, which is what makes two runs
produce the same catalog.

## Known limitations

- **Nutrition is an estimate.** It depends on the ingredient names the dataset
  provides. When a recipe's list leaves out an ingredient (pasta, for example), its
  carbohydrates are understated and it can be flagged low-carb when it is not.
- **Servings are mostly estimated.** Only 7% of recipes state them; 89% are derived from
  total weight, which shifts every per-serving number.
- **Labels are imperfect.** Cuisine is right about 84% of the time and meal type about
  72%, which is why neither is used as a hard search filter.
- **Time is estimated from the text.** A recipe that never states a duration gets only
  the preparation estimate.
- **Qdrant local mode** warns above 20,000 points. Search is well inside the time
  target at 30,000, so it was kept; a larger catalog would need the Qdrant server.
