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
| Orchestrator and search agents, conversation in the terminal | Done |
| Language detection, comparison questions, recipe image, memory across sessions | Not started |
| Tracing and evaluation suite | Not started |
| Chat interface | Not started |

This README documents the three changes built so far: `add-recipe-data-pipeline`
(everything from the raw dataset to a searchable catalog of 30,000 recipes),
`add-recipes-mcp-server` (that search offered to agents as tools) and
`add-conversation-agents` (the two agents that hold a conversation and find recipes).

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
are needed for the pipeline, the search or the MCP server. Talking to the assistant
needs an OpenRouter API key (see [Conversation agents](#conversation-agents)).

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

## Conversation agents

Two agents turn the recipe tools into a conversation. Both are LangGraph graphs and
call their models through OpenRouter.

```
person ── message ──> ORCHESTRATOR ── brief ──> SEARCH AGENT ── tool calls ──> recipes MCP server
       <── reply ───  owns the state <─ result ─  works in a loop <── results ──  (search, get, compare)
```

| | Orchestrator | Search agent |
|---|---|---|
| Job | Decide what each message needs, keep the conversation state, write the reply | Find the recipes that fit a brief |
| Sees | The last 12 messages and the state: preferences, recipes shown, recipe chosen | Only the brief: a description, limits, diet restrictions, ingredients to avoid, ids to leave out |
| Shape | Fixed: understand, then answer, search or present | A loop: the model picks each step after reading the last result |
| Limit per message | 3 model calls, 1 search | 8 steps |

### Starting a conversation

Put your OpenRouter key in a `.env` file first. The file is ignored by git.

```bash
cp .env.example .env
```

Then, with the search index built:

```bash
.venv/bin/tastyai-chat
```

The command starts the recipes MCP server itself (about 10 seconds), stops it when you
type `exit`, and prints "Searching recipes..." while a search runs. `--verbose` shows
every model call with its tokens. Without a key or without an index it stops with a
message that says what is missing.

| Variable | Effect |
|---|---|
| `OPENROUTER_API_KEY` | Required. Read from the environment or from `.env` in the current folder |
| `TASTYAI_ORCHESTRATOR_MODEL` | Model of the orchestrator (default `anthropic/claude-haiku-5.5`) |
| `TASTYAI_SEARCH_MODEL` | Model of the search agent (default `anthropic/claude-haiku-5.5`) |

### What one message goes through

1. **Understand** (one model call): the orchestrator returns an action and the complete,
   updated preferences as a typed record. The actions are `answer`, `ask` (one
   clarifying question), `search`, `present` (the person chose a recipe) and `decline`
   (not about food).
2. **Search**, when asked for: code builds the brief from the state, and the search
   agent runs once. It searches, reads the results, and searches again with other words
   or a looser limit until it has enough, then submits recipe ids with a reason each.
3. **Reply**: for suggestions, one more model call writes an opening and a closing
   sentence. Everything else in the reply is written by code.

A follow-up such as "something quicker" is a new search: the understand step turns it
into a time limit below the recipes already shown, every earlier preference still
applies, and recipes already shown are left out.

### What the model decides and what code guarantees

A model can ignore an instruction, so every rule that must always hold is code.

| Rule | How it is enforced |
|---|---|
| Only recipes the tools returned | The search agent records every tool result; an id that is not in the record is dropped |
| Times, servings and nutrition are the catalog's | Copied from the tool result, never from the model's text |
| Diet restrictions are never loosened | Recipes that break a flag are dropped, whatever the model proposes |
| Ingredients to avoid | Code fetches each proposed recipe and looks for the word in its ingredients (singular and plural) |
| Recipes already shown are not repeated | Their ids go in the brief and are dropped from the result |
| Loosened limits are reported | Worked out by comparing the returned recipes with the brief, and stated in the reply |
| The full recipe is exact | Ingredients and directions are written out by code from `get_recipe` |
| A turn has a maximum cost | Model calls are counted, retries included; the fourth call in a turn is refused |

When something fails, the conversation continues: a failed model call is retried once
and then answered with a short apology, output that does not match its record is sent
back to the model once with the reason, and a search that cannot be done is reported
as such. The state is kept in every case.

### Measured with the real models

The live tests ran on `anthropic/claude-haiku-5.5` ($0.10 per million input tokens,
$0.50 per million output tokens on OpenRouter on 2026-12-16):

| Live test | Model calls | Input tokens | Output tokens | Cost |
|---|---|---|---|---|
| Search agent, demo request (1 search, then submit) | 2 | 7,111 | 449 | $0.0009 |
| Demo conversation: request, "something quicker", choice | 9 | 24,364 | 1,526 | $0.0032 |
| Four understanding checks (one call each) | 4 | 9,189 | 763 | $0.0013 |
| **All six tests** | **15** | **40,664** | **2,738** | **$0.0054** |

- **A search turn** took 4 model calls: understand, two search agent steps, and the
  reply sentences. The limits allow up to 3 orchestrator calls and 8 agent steps.
- **Every orchestrator call sends about 2,300 input tokens** even for "hello": the
  system prompt, the state and the record it must fill in.
- **Hidden reasoning is off** (`MODEL_REASONING_ENABLED` in `settings.py`). By default
  the model adds about 200 reasoning tokens to every call, and they count as output:
  that was enough to cut a reply off at the 500-token limit, which the first live run
  showed. A reply that is cut off is now sent back to the model, never read as "nothing
  found".

The demo conversation, as the live test printed it (shortened):

```
you> Hi, I'm looking for a low-carb Italian dinner.
tastyai> A low-carb Italian dinner sounds delicious, and I've found a few options that should fit the bill nicely.
  1. Chicken Parmesan (Low-Carb, Keto) - 42 min, 785.8 kcal and 13.3 g carbs per serving. ...
  2. Chicken & Cabbage Alfredo-Low Carb - 18 min, 364.8 kcal and 7.1 g carbs per serving. ...
  3. Low Carb Lasagna - 65 min, 609.4 kcal and 16.4 g carbs per serving. ...
you> These look good, but I don't have much time. Do you have something quicker?
tastyai> Of course, I can point you toward options that come together much faster.
  1. Italian Chicken - 11 min, 333.8 kcal and 10.9 g carbs per serving. ...
  2. Quick And Easy Lasagna - 13 min, 663.6 kcal and 15.2 g carbs per serving. ...
  3. Easy Cheese Ravioli - 13 min, 258 kcal and 13.2 g carbs per serving. ...
you> I'll take the first one.
tastyai> Italian Chicken
  Total time: 11 min   Servings: 3
  Nutrition per serving (estimate): 333.8 kcal, 43.5 g protein, 10.9 g carbohydrates, 12.2 g fat
  Ingredients: ...   Directions: ...
```

The second list shows a known weakness of the data, not of the agents: a lasagna and a
ravioli dish are flagged low-carb because the dataset's ingredient names for them leave
the pasta out (see [Known limitations](#known-limitations)).

### Not in this change

The assistant answers in English only, has no memory between sessions, does not
generate an image, and is not asked to answer comparison questions ("how does the first
compare to the second?"). Each of these is a later change.

## Tests

```bash
.venv/bin/pytest
```

There are 208 tests, one or more per scenario in the specs. A plain `pytest` runs 202
of them and spends nothing.

- **183 need no dataset and no API key.**
  - The pipeline tests run on a small fixture: 1,000 sampled rows plus 15 hand-written
    rows that cover every cleaning scenario. They include a full pipeline run on the
    fixture and a check that two runs give an identical catalog.
  - The MCP tool tests call the server through FastMCP's in-memory client against a
    small index built from the same fixture. One test starts the real command as a
    child process and checks that only protocol messages reach standard output.
  - The agent tests replace the model with a scripted one that returns prepared replies
    and tool calls in order, so they cost nothing and always give the same result. The
    search agent's tools are real (the small index); the orchestrator is tested with a
    stand-in for the search agent, and once joined to the real one.
- **19 are marked `full_data`:** they check the real catalog and index (required fields,
  demo coverage, English and Spanish queries, filters, lookup by id, search time under
  300 ms), and the MCP server on the real index (started over stdio, Spanish query,
  median tool search time under 500 ms). They are skipped when `data/` has not been
  built.
- **6 are marked `live`:** they call the real models through OpenRouter and spend
  credit, so they are skipped unless asked for. They cover the demo request for the
  search agent, the demo conversation (request, refinement, choice) and four
  understanding checks.

To run the live tests, with `OPENROUTER_API_KEY` in `.env`:

```bash
.venv/bin/pytest --live -m live -s
```

To run only the tests that don't load the embedding model:

```bash
.venv/bin/pytest -m "not slow"
```

## Project layout

```
openspec/
  specs/                       Current specs, one folder per capability (five so far)
  changes/                     Changes in progress
  changes/archive/             Finished changes: proposal, design, tasks, specs
src/tastyai/agents/
  orchestrator.py              The orchestrator: one turn as a graph, the conversation state
  search_agent.py              The search agent: the loop of model and tools
  checks.py                    Code that checks what the search agent's model proposes
  records.py                   Preferences, brief, result and state records
  render.py                    Replies written by code: suggestions, the full recipe
  prompts.py                   The system prompts
  llm.py                       OpenRouter setup; every model call, counted and logged
  tools.py                     The connection to the recipes MCP server
  cli.py                       The tastyai-chat command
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
| `2026-12-16-add-conversation-agents` | D1 to D16 | 56 |

The requirements and their scenarios live in `openspec/specs/`, one folder per
capability: `recipe-catalog`, `recipe-search`, `recipes-mcp`, `recipe-agent` and
`conversation-orchestrator`.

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
