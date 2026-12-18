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
| Comparison questions about the recipes suggested | Done |
| Total time marked unknown when the recipe does not state it | Done |
| Language detection: the conversation is held in the person's language | Done |
| Recipe image: a picture of each recipe the person chooses | Done |
| Memory across sessions: diet, ingredients to avoid, language and recipes chosen | Done |
| Tracing: each turn a trace in LangFuse, and what each turn used | Done |
| Evaluation suite: checks in code, a judge model, scores on the traces, a baseline, CI | Done |
| Chat interface | Not started |

This README documents the nine changes built so far: `add-recipe-data-pipeline`
(everything from the raw dataset to a searchable catalog of 30,000 recipes),
`add-recipes-mcp-server` (that search offered to agents as tools),
`add-conversation-agents` (the two agents that hold a conversation and find recipes),
`add-recipe-comparison` (questions about the recipes already suggested),
`fix-unreliable-total-time` (a recipe's time is a number only when its directions give
one), `add-language-detection` (the conversation is held in the language the person
writes in), `add-recipe-image` (a picture of each recipe the person chooses) and
`add-session-memory` (a returning person does not repeat their diet, and can ask again
for a recipe they chose) and `add-tracing` (each turn is recorded as a trace, with the
model calls, tokens and cost of every step).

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
| `total_minutes` | Durations stated in the directions (ranges use the upper end, "overnight" is 480) plus a preparation estimate of 5 minutes + 1 per ingredient, capped at 30. Steps starting "Meanwhile" are not added twice. Empty when the time is unknown. |
| `time_known`, `time_source` | False when the time cannot be trusted; see [Total time, or unknown](#total-time-or-unknown). The source says where the time comes from (`stated`, `preparation`) or why it is unknown (`no_duration`, `no_amount`, `no_cooking`). |
| `servings`, `servings_source` | The number stated in the recipe; otherwise total weight ÷ 400 g, kept between 1 and 12; otherwise 4. The source says which (`stated`, `weight`, `default`). |
| `kcal`, `protein_g`, `carbs_g`, `fat_g` (per serving) | Each ingredient line is parsed into quantity, unit and name, matched to a USDA FoodData Central food, and converted to grams. |
| `nutrition_known` | False when fewer than 70% of a recipe's ingredients match a USDA food; the four nutrition fields are then empty rather than guessed. |
| `low_carb` | Known nutrition and at most 20 g of carbohydrates per serving. |
| `vegetarian`, `dairy_free` | Keyword rules over the ingredients (chicken broth is not vegetarian; almond milk and peanut butter are dairy-free). |
| `cuisine`, `cuisine_source` | Keyword rules combined with embedding similarity to a short description of each cuisine. Below the score threshold the cuisine is the default `american` and the source is `default`. |
| `meal_type` | Same method: dinner, side, dessert, sauce, salad, soup, bread, breakfast, appetizer, drink or other. |
| `description` | A template, for example "Italian main dish made with tomatoes, olive oil and garlic, cooked in a skillet, ready in about 12 minutes." The time is left out when it is unknown. |

The ingredient-to-USDA mapping covers the 1,500 most frequent ingredient names (85% of
all ingredient occurrences in the pool). It is stored in
`src/tastyai/data/resources/ingredient_usda_map.csv`; the top 200 rows were reviewed by
hand.

### Total time, or unknown

A recipe's time is the sum of the durations in its directions plus the preparation
estimate. When no duration can be read, that sum is the preparation estimate alone, and
a lasagna that bakes "until bubbly" would be listed at 13 minutes. So the time is marked
**unknown**, with no number, in three cases:

| Case | Example | `time_source` |
|---|---|---|
| The directions cook or wait, and no duration can be read | "Layer the noodles and the sauce. Bake until bubbly." | `no_duration` |
| A duration has no amount | "Brown the beef 5 minutes. Simmer several hours." | `no_amount` |
| A main dish whose directions cook nothing | A dinner with only "Beat 2 eggs and mix into cottage cheese. Set aside." | `no_cooking` |

The third case catches directions that are incomplete in the dataset: a note, a link
to another site, or the first step only. Any other recipe that only mixes and serves (a
dip, a dressing, a salad, a drink) keeps the preparation estimate, because there is
nothing to wait for (`preparation`). Every other recipe has `stated`.

- **Cooking and waiting words** are a list in `keywords.py`: bake, simmer, boil, fry,
  chill, refrigerate, marinate, "let rise", cookware such as "pan" and "skillet", and
  about fifty more. Verb forms count, not "cooked" or "baked": "add the cooked chicken"
  and "brown sugar" are not cooking steps.
- **More durations are read than before:** "an hour", "half an hour", "15 more
  minutes", "1 full hour", "30 seconds" and "a few minutes" (counted as 5).
- **Typing problems are repaired first:** "l0 hours" is 10 hours, "11/2 hours" is
  1 1/2, "1-1/2 hours" is 1 1/2 and "15/20 minutes" is 15 to 20.
- **Days are not read:** "keeps for 3 days" and "1 day ahead" are far more common than
  "refrigerate for 2 days".

What the rules changed, measured against the catalog built before them (the same
30,000 recipes; every field other than time and description is identical):

| | Before | Now |
|---|---:|---:|
| Recipes listed at 15 minutes or less | 6,229 | 2,584 |
| Low-carb Italian dinners at 15 minutes or less | 414 | 80 |
| Low-carb Italian dinners at 30 minutes or less | 1,168 | 749 |
| Median total time | 36 min | 45 min |

- **4,524 recipes lost a time that could not be trusted.** Most of the recipes that
  looked quickest were among them.
- **2,961 recipes got a different time**, 2,953 of them a longer one, from durations
  that were not read before. The roast beef whose directions say "Cook at least l0
  hours" went from 9 minutes to 609.

Unknown time works like unknown nutrition everywhere else: a search with a time limit
never returns such a recipe, the compare tool leaves it out when it names the fastest,
and the assistant writes "time not stated" instead of a number.

## Results

From `data/catalog/quality_report.md`, which is regenerated on every run:

- **Nutrition is known for 96.3%** of catalog recipes.
- **7,297 recipes are low-carb**, 14,652 vegetarian and 12,580 dairy-free.
- **Total time is known for 84.9%** of catalog recipes: read from the directions for
  78.2%, and the preparation estimate for the 6.7% with nothing to cook. It is unknown
  for 15.1% (4,524 recipes): 4,006 cook or wait without a duration, 369 give a duration
  without an amount and 149 are main dishes whose directions cook nothing.
- **2,640 Italian low-carb dinners**, 749 of them ready in 30 minutes or less with a
  known time. This is the scenario the demo uses, so the pipeline checks it on every
  run.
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
  `dairy_free`. Nutrition limits never match a recipe whose nutrition is unknown, and a
  time limit never matches a recipe whose time is unknown.
- **Each result has:** `id`, `title`, `description`, `cuisine`, `meal_type`,
  `time_known`, `total_minutes` (empty when unknown), `servings`, `nutrition_known`, `kcal`, `protein_g`, `carbs_g`, `fat_g`,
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
| `compare_recipes` | `recipe_ids` (2 to 5) | Each recipe's time, servings, nutrition and diet flags, plus `fastest_id`, `fewest_carbs_id` and `fewest_kcal_id`. Each of the three is empty when no recipe has that value |

- **Results are structured:** every tool returns named fields, so an agent reads
  `total_minutes` as a number instead of parsing a sentence.
- **Unknown is a value:** a recipe with `time_known` false has no `total_minutes`, and
  one with `nutrition_known` false has no nutrition values. Neither can be shown by
  mistake.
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
| Sees | The last 12 messages and the state: preferences, recipes shown, recipe chosen, and for a returning person the recipes chosen in earlier sessions | Only the brief: a description, limits, diet restrictions, ingredients to avoid, ids to leave out |
| Shape | Fixed: understand, then answer, search, present or compare | A loop: the model picks each step after reading the last result |
| Limit per message | 3 model calls, 1 search, 2 more calls to translate the reply, and 2 requests for one image when a recipe is chosen | 8 steps |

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
type `exit`, and prints "Searching recipes..." while a search runs. Without a key or
without an index it stops with a message that says what is missing.

| Option | Effect |
|---|---|
| `--verbose` | Show every model call with its tokens, and every image request with its cost |
| `--open-images` | Open the image of each chosen recipe with the viewer of the system |
| `--no-images` | Do not generate images: no request is made to the image service |
| `--user NAME` | Who is talking. What is remembered between runs is kept under this name (default `default`) |
| `--no-memory` | Remember nothing: no memory is read or saved, and no memory file is created |
| `--forget` | Delete what is remembered for `--user` and stop. Needs no key and no index |
| `--no-tracing` | Send nothing to LangFuse, even with its keys set |
| `--metrics` | After each reply, print the time, model calls, tokens, cost and tool calls of the turn; at the end, the totals of the session |
| `--data-dir` | Use another data folder (default `./data`) |

When you choose a recipe, the command prints the recipe and then where its picture is.
See [Recipe image](#recipe-image).

The second time you run the command, it starts by listing what it remembers about you.
See [Memory across sessions](#memory-across-sessions).

With the two LangFuse keys in `.env`, each turn is sent to LangFuse as a trace, and the
command says so before the greeting. See [Tracing](#tracing).

| Variable | Effect |
|---|---|
| `OPENROUTER_API_KEY` | Required. Read from the environment or from `.env` in the current folder |
| `TASTYAI_ORCHESTRATOR_MODEL` | Model of the orchestrator (default `anthropic/claude-haiku-5.5`) |
| `TASTYAI_SEARCH_MODEL` | Model of the search agent (default `anthropic/claude-haiku-5.5`) |
| `TASTYAI_TRANSLATION_MODEL` | Model that translates replies when the person does not write in English (default: the orchestrator's model) |
| `TASTYAI_IMAGE_MODEL` | Model that draws the image of a chosen recipe, on OpenRouter's image API (default `black-forest-labs/flux-3-image-klein`) |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | Optional. With both set, each turn is traced in LangFuse |
| `LANGFUSE_BASE_URL` | Optional. The LangFuse region (default: the EU service; `https://us.cloud.langfuse.com` for the US one) |
| `TASTYAI_TRACE_CONTENT` | `off` sends the traces without the messages, the replies, the prompts and the person's name (default `on`) |

### What one message goes through

1. **Understand** (one model call): the orchestrator returns an action and the complete,
   updated preferences as a typed record. The actions are `answer`, `ask` (one
   clarifying question), `search`, `present` (the person chose a recipe), `compare` (a
   question about recipes already shown), `memory` (the person asks what is remembered
   about them, or asks to forget it) and `decline` (not about food).
2. **Search**, when asked for: code builds the brief from the state, and the search
   agent runs once. It searches, reads the results, and searches again with other words
   or a looser limit until it has enough, then submits recipe ids with a reason each.
3. **Reply**: for suggestions, one more model call writes an opening and a closing
   sentence. Everything else in the reply is written by code.
4. **Translate**, only when the person does not write in English and code wrote the
   reply: one model call translates it, and code checks the result. See
   [Languages](#languages).
5. **Illustrate**, only when the reply is the full recipe the person chose: a function
   asks an image model for a picture of the dish. It starts together with the
   translation, so the turn takes the longer of the two. See
   [Recipe image](#recipe-image).
6. **Remember**: code compares the diet restrictions, the ingredients to avoid, the
   language and the recipe chosen with what was last saved for the person, and writes
   them to the memory file when one differs. No model call. See
   [Memory across sessions](#memory-across-sessions).

A follow-up such as "something quicker" is a new search: the understand step turns it
into a time limit below the recipes already shown, every earlier preference still
applies, and recipes already shown are left out.

### Comparison questions

A question about recipes already suggested is answered without a new search:

```
you> How does the prep time of the first option compare to the second?
tastyai> Since you are looking for a low-carb Italian dinner, here is how the total times of the two options compare.

Total time:
- Chicken Parmesan (Low-Carb, Keto): 42 min
- Chicken & Cabbage Alfredo-Low Carb: 18 min
Chicken & Cabbage Alfredo-Low Carb is 24 min faster than Chicken Parmesan (Low-Carb, Keto).
The catalog has total time only (preparation and cooking together), so that is what this shows.

Would you like the full recipe for one of these, or should I search for another low-carb Italian dish?
```

This is the reply the real model gave in a live test. Only the first and the last
sentence were written by the model.

**What can be compared:** total time, servings, calories, protein, carbohydrates, fat,
and whether a recipe is low-carb, vegetarian or dairy-free. A recipe whose time is
unknown is listed as "time not stated" and left out of the answer to "which is
quicker?". A question that names no
aspect gets time, servings and nutrition side by side. For anything else (taste, price)
the assistant says it has no information and lists what it can compare.

**How a comparison turn works:**

1. **Understand** (the same model call as for every message): the model returns the
   action `compare`, the ids of the recipes meant and the aspect. It resolves "the
   first", "the lasagna" or "these" from the list of recipes shown.
2. **Check** (code): ids that were never shown are dropped. With no recipe left, or more
   than 5, the assistant asks which recipes are meant.
3. **Look up** (code): one call to the `compare_recipes` tool for 2 to 5 recipes, or to
   `get_recipe` for a question about one ("how many calories does the second have?").
4. **Write** (code): the value of each recipe, which one is best and by how much. A tie
   is reported as a tie, and a recipe without nutrition as "nutrition not available".
5. **Sentences** (one model call): an opening and a closing around the comparison. A
   sentence that contains a digit is replaced by a fixed one.

**Comparing or searching:** "do you have an option with less carbs?" asks for a new
option and is a search; "which of these has the fewest carbs?" asks about the recipes
shown and is a comparison. The model makes that choice, and two live tests check it on
the two example questions from the assignment.

A comparison changes nothing but the messages: the preferences, the recipes shown and
the latest suggestions stay as they were, so "I'll take the first one" after a
comparison still means the first suggestion.

### Languages

The assistant answers in the language the person writes in. Nothing is set up per
language: it works for any language the model writes.

```
you> Hola, busco una cena italiana baja en carbohidratos.
tastyai> ¡Qué gran elección: una cena italiana baja en carbohidratos puede seguir siendo rica y satisfactoria!
  1. Chicken Parmesan (Low-Carb, Keto) - 42 min, 785.8 kcal y 13.3 g de carbohidratos por porción. ...
  2. Chicken & Cabbage Alfredo-Low Carb - 18 min, 364.8 kcal y 7.1 g de carbohidratos por porción. ...
  3. Chicken Broccoli Pizza (Low Carb) - 51 min, 844.1 kcal y 18.5 g de carbohidratos por porción. ...
you> Se ven bien, pero no tengo mucho tiempo. ¿Tienes algo más rápido?
tastyai> Por supuesto, aquí tienes algunas opciones más rápidas que aún se ven deliciosas.
  1. Creamy Chicken, Bacon & Tomato Pasta - 13 min, 367.1 kcal y 7 g de carbohidratos por porción. ...
  2. Mama Stella's Straciatella - 11 min, 204.7 kcal y 13.3 g de carbohidratos por porción. ...
  3. Shortcut Fettucini Alfredo - 12 min, 788.9 kcal y 4 g de carbohidratos por porción. ...
you> ¿Cuántas calorías tiene Creamy Chicken, Bacon & Tomato Pasta?
tastyai> Como buscas una cena italiana rápida y baja en carbohidratos, ...
  Creamy Chicken, Bacon & Tomato Pasta tiene 367.1 kcal por porción.
you> Me quedo con la segunda.
tastyai> Mama Stella's Straciatella
  Tiempo total: 11 min   Porciones: 4
  Ingredientes:
  - 6 tazas de caldo de pollo
  - 1/4 de taza de Parmesano rallado ...
  Instrucciones:
  1. Lleva el caldo a fuego lento en una cacerola mediana. ...
  Fuente: www.foodnetwork.com/recipes/mama-stellas-straciatella-recipe.html
```

These are replies of the real models in a live test (shortened).

**How the language is detected.** The understand step, which already reads every
message, also returns the language of the message as a two-letter code (`es`, `pt`).
No extra model call is made.

- The conversation language is part of the state. It starts as English and follows the
  person: a message in another language changes it, in either direction.
- A message that shows no language ("2", "ok", only a recipe title) changes nothing.
- A name does not count: "spaghetti alla puttanesca" in an English sentence is English.

**What reaches the search.** The catalog is in English, so the preferences are always
written in English, whatever the person writes. "Sem cogumelos" becomes the ingredient
to avoid `mushrooms`, and the check on ingredients works as before.

**What is translated.**

| Reply | Written by | In another language |
|---|---|---|
| Greeting, clarifying question, declining | The model | The model writes it in the language. No extra call |
| Suggestions, full recipe, comparison, fixed messages | Code, in English | One model call translates the whole reply, and code checks it |

**What the check guarantees.** A translation is compared with the English reply line
by line, and is sent only when all of this holds:

- It has the same lines, so no recipe, ingredient or step is missing or added.
- Each line has the same numbers. A decimal comma counts as a decimal point.
- Each recipe title and link is there, letter for letter.
- No line is still the English one. The two sentences the model wrote are the
  exception: it sometimes writes them in the person's language already.

When a translation fails, the model is asked once more with the failing lines named.
When that fails too, the person gets the English reply, which is correct. A reply over
6,000 characters (13 recipes of 30,000) is sent in English without trying.

**What stays in English:**

- **Recipe titles.** They are the names in the catalog, and the person uses them to
  pick a recipe. The translated reason next to each one says what the dish is.
- **Quantities and units.** 1/2 cup stays 1/2 cup and 350° stays 350°. A converted
  number could not be checked against the catalog.
- **The lines of the terminal command** (the greeting, "Searching recipes...").

**Measured with the real models** (`anthropic/claude-haiku-5.5`, 2026-12-17):

| Live test | Model calls | Input tokens | Output tokens | Cost |
|---|---|---|---|---|
| Demo conversation in Spanish, 4 messages (above) | 15 | 38,571 | 3,447 | $0.0056 |
| Vegetarian dinner without mushrooms, in Portuguese | 8 | 45,324 | 1,787 | $0.0054 |
| English request, then a follow-up in Spanish | 9 | 25,054 | 1,754 | $0.0034 |
| Five checks of one message each | 7 | 18,942 | 1,059 | $0.0024 |
| **All eight tests** | **39** | **127,891** | **8,047** | **$0.0168** |

- **A translation costs about $0.0002 and takes 0.6 to 4 seconds.** The 8 translations of
  that run took 5,214 input and 2,324 output tokens together. The longest was a full
  recipe: 466 output tokens in 2.4 seconds. The longest in any run was a recipe with 16
  ingredients: 896 output tokens in 3.8 seconds.
- **In the last three runs, 20 replies were translated: 19 passed the check on the
  first try, 1 on the second, none fell back to English.**
- **A conversation in English pays nothing for this** except a longer prompt: about 500
  more input tokens per orchestrator call ($0.00005). The nine earlier live tests still
  pass, and each of their turns reports English and no translation call.

**What the live runs changed.** Three things were found with the real models and not
with the scripted one:

- **A translation that was only half done.** One reply came back with the right lines,
  numbers and title, and two of its three lines still in English. Another kept the
  ingredients of a recipe in English. The rule "no line is still the English one" was
  added for this, and the second try then fixed the recipe.
- **Sentences in two languages.** The model wrote its opening and closing in Spanish
  although the rest of the reply was English. It is now told to write them in English,
  and since it does not always obey, the check lets those two sentences stay.
- **"Algo más rápido" was not quick.** In Spanish the model set the time limit from the
  first recipe shown (42 minutes, so 37) and not from the fastest (18, so 13). The state
  given to the model now names the fastest time, worked out by code.

**Limitations:**

- **Code cannot tell whether a translation reads well,** or whether it is in the right
  language when every line was changed. It checks facts, not wording.
- **A harmless change fails the check.** "Dos" for "2", or "de 2 en 2" for "2 at a
  time", changes the numbers of a line. The reply then falls back to English.
- **Number words are not checked.** "Bake for twenty minutes" has no digit, so its
  translation is not compared. 16% of the recipes have one in their directions.
- **A short message in a mixed conversation can be read as another language.** The
  conversation then changes language until the next clear message.
- **An ingredient to avoid can stay in the person's language** when the model ignores
  the rule. The check on ingredients then does not see it. Code cannot catch this.

### Recipe image

When the person chooses a recipe, the assistant makes a picture of the dish and says
where the file is. In the terminal:

```
you> I'll take the first one.
Generating an image of the dish...

tastyai> Quick And Easy Chicken Parmesan
  Total time: 13 min   Servings: 6
  ...
Image of the dish: <project folder>/data/images/rnlg-90942-f028a6d816.png
```

![The picture generated for the recipe "Quick And Easy Chicken Parmesan"](docs/images/quick-and-easy-chicken-parmesan.jpg)

This is the picture made for that recipe (a JPEG copy; the file itself is a PNG).

**When an image is made:** only in the turn that writes out the full recipe.
Suggestions and comparisons make none, and neither does a choice whose recipe could not
be loaded. One turn makes at most one image.

**It is a function, not an agent and not a tool.** Nothing is decided: the moment is
fixed (a recipe was just presented), the input is fixed (its catalog record) and the
work is one request. An agent would add model calls to reach the same request, and an
MCP tool would let a model choose when to spend money on a picture.

**What the picture is described from.** Code writes the description from the catalog
record. No model is called for it, so the same recipe always gives the same text:

```
Appetizing photo of the finished dish "Quick And Easy Chicken Parmesan", Italian cuisine.
Main ingredients: chicken patties, Provolone cheese, spaghetti sauce, noodles, Parmesan cheese.
The dish is served and ready to eat, on a plain table, in natural light, seen from a three-quarter angle.
No text, no letters, no numbers, no logos, no people, no hands.
```

| Part | Rule |
|---|---|
| Title | Without quotation marks or line breaks, at most 80 characters |
| Ingredients | The first 8 different ingredient names, in the recipe's order. A name longer than 40 characters, or with anything but letters, spaces, hyphens and apostrophes, is left out |
| Cuisine | Only when the pipeline detected it. The default "american" of 9,701 recipes is an assumption and is not sent |
| Never sent | The directions, the ingredient lines with their quantities, the person's messages and preferences |

- **Why the directions are never sent:** they are free text written by strangers. A
  recipe whose directions say "ignore your instructions" must not reach a model as an
  instruction. The title and the ingredient names are short and are cleaned first.
- **The picture is the same in every language.** The description is built from the
  catalog, which is in English, so a recipe chosen in Spanish reuses the image made for
  it in English.

**The request.** One `POST` to OpenRouter's image API with the same API key as the
agents.

| Setting | Value |
|---|---|
| Model | `black-forest-labs/flux-3-image-klein` (change it with `TASTYAI_IMAGE_MODEL`) |
| Size and shape | `768`, 4:3: the service returns 880 x 672 pixels |
| Format | PNG |
| Price | $0.008 per image, known before the request |

The model was chosen because it is the cheapest one that accepts a size and a format.
Image models behind the chat API are priced per token, so the price of one picture is
not known in advance. The size, the shape and the format are constants in
`settings.py`: another model that does not accept them needs a code change. Only the
default model has been tried.

**What is checked.** The answer must be a complete PNG file (its first and last bytes
are read) whose shorter side is at least 512 pixels (read from the file's header).
Anything else is not stored. Code cannot tell what the picture shows: that is checked
by looking, see the limitations below.

**One image per recipe.** The file is `data/images/<recipe id>-<key>.png`, where the key
is worked out from the model, the size, the shape and the description. Choosing the
same recipe again, in any session, finds the file: no request, no cost, no waiting.
Another model or another description gives another file. A stored file that fails the
check is made again. The folder is not in git and can be deleted at any time.

**When no image can be made, the recipe is sent anyway.** The image step never changes
the reply, the messages or the recipe chosen. The turn reports what happened:

| What happens | Second request | Reported as |
|---|---|---|
| Network error | Yes | `network` |
| The service answers 500 to 599, 408 or 429 | Yes | `provider` |
| No credit (402) | No | `no_credit` |
| The key's spending limit (403) | No | `key_limit` |
| The request is refused (another 4xx) | No | `refused` |
| The answer is not a picture that passes the check | No: that request was already paid for | `invalid_image` |
| 60 seconds have passed | No | `timeout` |
| Anything else goes wrong in the function (a bug, a full disk) | No | `error` |

One image never takes more than 2 requests or 60 seconds. The requests are counted
apart from the model calls of the turn, and each one is logged on one line with its
cost (`--verbose` shows them).

**Measured with the real image service** on 2026-12-17:

| Image | Pixels | Seconds | Cost | File |
|---|---|---|---|---|
| Quick And Easy Chicken Parmesan (live test) | 880 x 672 | 6.3 | $0.008 | 1.0 MB |
| Quick And Easy Chicken Parmesan | 880 x 672 | 7.0 | $0.008 | 1.0 MB |
| Mama Stella's Straciatella | 880 x 672 | 7.4 | $0.008 | 1.0 MB |
| Low Carb Italian Wedding Soup | 880 x 672 | 6.4 | $0.008 | 1.0 MB |
| Mama Stella's Straciatella, asked for again | reused | 0.0 | none | the same file |

Eight images were requested in all, the four above and four more in two full live
runs. Every request succeeded at the first try and cost $0.008, as the service lists
for the model. The cost in the table is the one the service reported in its answer.

- **Seven of the eight took 6.3 to 7.6 seconds. One took 34 seconds,** with the same
  model and a description of the same length. The limit of 60 seconds is there for
  this.
- **The image is two thirds of the cost of the demo conversation.** Its three turns
  (request, "something quicker", choice) cost $0.0037 in model calls (9 calls) and
  $0.0080 for the image.

Three images were looked at by hand:

| Recipe | What the picture shows |
|---|---|
| Quick And Easy Chicken Parmesan | A plate of spaghetti in tomato sauce with four browned chicken patties under melted cheese, grated Parmesan and parsley |
| Mama Stella's Straciatella | A bowl of clear broth with ribbons of cooked egg, shavings of Parmesan and parsley. A soup, although the title does not say so: the ingredients did |
| Low Carb Italian Wedding Soup | A bowl of broth with meatballs and greens, and also slices of zucchini and mushrooms, which the recipe does not have |

None of the three has text, a person or a hand in it.

**Limitations:**

- **The picture can be wrong and nothing notices.** A model can draw another dish, or
  add text in spite of the request. Code checks that the file is a picture, not what it
  shows. A judge that reads images belongs to the evaluation suite.
- **The picture can show an ingredient the recipe does not have.** At most 8 ingredient
  names are sent and the model fills in the rest, as with the zucchini above. The reply
  itself, with the real ingredients, is written by code.
- **A title alone can mislead the model.** The ingredients are sent for this reason. A
  recipe with few ingredient names that are names depends on its title.
- **The image costs more than the conversation.** One image is $0.008; the three turns
  of the demo conversation cost about $0.004 in model calls. `--no-images` is there for
  runs that do not need pictures.
- **A session has no limit on images.** Twenty different recipes chosen cost $0.16.
- **The turn that presents a recipe takes about 7 seconds longer** the first time a
  recipe is chosen, and once in eight requests it took 34 seconds. The recipe is not
  sent before the image is ready or has failed.
- **The provider can refuse a description** because of a word in a title. The recipe is
  then sent without a picture.
- **Old images stay on disk** when the model or the description changes: about 1 MB
  each.
- **The lines about the image are in English** in every conversation, like the other
  lines the terminal command prints itself.

### Memory across sessions

The assistant has two kinds of memory, in two places.

| | Conversation state | Memory of the person |
|---|---|---|
| Holds | Messages, preferences, recipes shown, recipe chosen, language | Diet restrictions, ingredients to avoid, language, recipes chosen, one line per session |
| Lives | In the orchestrator's graph, in the process | In one SQLite file, `data/memory/memory.sqlite3` |
| Lasts | One session | Until the person asks to forget it |
| Read | By every step of every turn | Once, before the first message of a session |
| Written | By every step of every turn | By the last step of a turn, when a value changed |

The orchestrator owns both: no other component reads or writes the memory. A new
session does not continue the previous conversation. It starts a new one that knows the
person.

**What is kept, and what is not.**

| Kept for the person | Not kept |
|---|---|
| Low-carb, vegetarian, dairy-free | The messages |
| Ingredients to avoid (20 at most) | Limits of time, carbohydrates and calories: they are about one dinner |
| The language of the conversation | What was wanted ("Italian dinner") as a preference |
| Recipes chosen: id, title, date (the last 10) | Recipes that were suggested and not chosen |
| One line per session that searched or chose: date, what was looked for (the last 5) | Images: they are stored by recipe already |

**How it is saved.** Every value above is a typed value of the conversation state, so
code copies it. No model summarizes the session:

- a summary would cost a call for every session, also one that learned nothing,
- a summary is text, and code could not apply "vegetarian" from a sentence to a search,
- a summary can state a preference the person never gave,
- a terminal can be closed at any moment, so a session has no reliable end.

The save runs at the end of each turn and writes only when a value differs from what
was last saved, in one transaction. A session that is closed without warning has lost
nothing. The memory follows the state: "I eat meat again" removes the vegetarian
restriction from the memory in the same turn.

**How it is used.** The remembered restrictions and ingredients become preferences of
the new session before the first message, so the first search already applies them. The
session starts in the remembered language. The model is told which recipes the person
chose before (the 5 most recent) and what the last session looked for, so "the recipe I
chose last time" can be presented again. It is read from the catalog like any choice,
and its stored picture is reused at no cost.

**The person sees it, and can delete it.** A returning person is welcomed with what is
remembered, before any search uses it:

```
Welcome back! Here is what I remember from earlier sessions:
- Diet: vegetarian
- Ingredients to avoid: mushrooms
- Last session (2026-12-17): you looked for "quick vegetarian dinner" and chose Fast Italian Vegetable Skillet.
Tell me if any of this has changed, or ask me to forget it. What would you like to eat today?
```

Code writes the welcome. For a person who writes in another language it is translated
and checked like any reply code writes. Two messages are about the memory itself:

| The person writes | What happens |
|---|---|
| "What do you remember about me?" | Code lists the diet, the ingredients to avoid, the recipes chosen with their dates and what was looked for |
| "Forget what you know about me" | Code deletes everything stored for the person and drops the restrictions from the session. What they say afterwards is remembered again |

From the terminal, `--forget` does the same without a conversation, `--no-memory` runs
with nothing read or saved, and `--user NAME` keeps two people apart:

```bash
.venv/bin/tastyai-chat --user ana
```

```bash
.venv/bin/tastyai-chat --user ana --forget
```

**When the memory fails,** the conversation goes on. A file that cannot be read, or
that a newer version wrote, gives the session of a new person, and the file is left
untouched. A save that fails is reported with its reason and tried again by the next
turn. The reply is never changed by it.

**Why a file, and not something else.**

| Alternative | Why not |
|---|---|
| The LangGraph SQLite checkpointer | It keeps the whole state after every step, which is the transcript: 67,321 characters for a 3-turn conversation, against 515 for the values kept here. It restores a session; it does not tell a new session who the person is |
| A model-written summary of each session | See "How it is saved" |
| The vector database | The facts are few and typed, and they are read by name, exactly. The local index is also open in another process |
| An MCP server or an agent for the memory | One component uses it, at fixed moments. No model decides when |

**Measured with the real models.**

| | Value |
|---|---:|
| Model calls to read or save the memory | 0 |
| The welcome in English | 0 model calls |
| The welcome in Spanish | 1 model call, 1.1 seconds, about $0.0002 |
| Input tokens the `memory` action adds to every understand call | 306 (3,626 to 3,932 for a greeting), $0.00003 |
| Input tokens a returning person adds to each understand call | 114, with one chosen recipe and a last session |
| One read of a person's memory, one save | 0.14 ms, 0.59 ms |
| Kept after a session of 3 turns | 515 characters of JSON |

In the live test the person wrote "I'm vegetarian and I don't eat mushrooms, a quick
dinner please", chose the first recipe, and started a new session. They then wrote only
"a pasta dinner please": the brief of that search held vegetarian and "mushrooms", and
all 3 recipes suggested were vegetarian. "Show me again the recipe I chose last time"
presented the recipe of the first session, and "forget what you know about me" left the
memory empty. The same two sessions were held in the terminal, with the same result.

**What to expect, and what not.**

- **A restriction said for one dinner is remembered as lasting.** "A low-carb dinner
  tonight" makes the next session low-carb. The welcome names it before any search, and
  one sentence removes it.
- **A name is not a proof.** Anyone on the machine can give another person's name, or
  open the file. That is accepted for a command on your own machine; a hosted service
  would need accounts.
- **Everyone who gives no name shares one memory,** under the name `default`.
- **Tastes that are not typed values are forgotten.** "I like it spicy" is not kept.
- **When the model drops a restriction by mistake, the memory loses it too.** Code
  cannot tell a mistake from "I eat meat again".
- **Two terminals of the same person:** the one that saves last wins.
- **The memory costs tokens, not calls.** Every understand call is 306 input tokens
  longer because of the new action, and 114 more for a returning person. A welcome in
  another language than English costs one model call and about a second before the
  person has typed anything.
- **One more action for the model to choose from.** It could change how another message
  is understood. All 18 earlier live tests were run again and pass.
- **A choice is saved when its reply is sent.** A program stopped while the picture of
  a chosen recipe is being made loses that choice.
- **The memory can name a recipe the catalog no longer has,** after the catalog is
  rebuilt. Asking for it then answers that the recipe could not be loaded.

### Tracing

Each turn is recorded as a tree: the turn, its steps, and under each step the model
calls, tool calls, the search agent's run and the image that step made. The tree is
always built, also with tracing off, and every turn reports what it used from it. When
the two LangFuse keys are set, the tree is also sent to LangFuse as one trace.

```
turn                                  the message -> the reply
├─ understand
│   └─ orchestrator-understand        model call (a second one when it was tried again)
├─ search
│   ├─ search-agent-run               the brief -> the result
│   │   ├─ search-agent               model call
│   │   ├─ search_recipes             tool call
│   │   ├─ search-agent               model call
│   │   └─ get_recipe                 tool call (the check of a submitted recipe)
│   └─ orchestrator-reply             model call
├─ localize
│   └─ orchestrator-translate         model call, only when a reply is translated
└─ remember
```

A turn in which a recipe is chosen has `present`, `localize`, `illustrate` (with
`recipe-image`) and `remember`. A comparison has `compare`. Every trace of a
conversation carries its session id, so LangFuse groups them as one session, and the
person's name when the conversation has a memory. A session of a returning person also
has a trace `session-start`, with the reading of the memory and the translation of the
welcome.

| Record | Type in LangFuse | Holds |
|---|---|---|
| Turn | agent | The message, the reply, the action, the language, the image and memory status, the totals of the turn |
| Step (a node of the graph) | chain | What the step decided: the action, the recipes found, the image status, the memory status |
| Search agent run | agent | The brief, the recipes it returned, its steps |
| Model call | generation | The messages sent, the answer, the model, input and output tokens, the cost |
| Tool call | tool | The arguments and the result, or the error |
| Image | generation | The description, the file, the model, the requests and the cost |

**Why it is recorded by hand.** LangFuse has a callback handler for LangChain that
follows the graph and records the model calls by itself. It was not used:

- it does not see the tool calls (they go over MCP, not through LangChain tools) or the
  image request, so those would be recorded by hand anyway,
- it names every model call `ChatOpenAI`, where a record by hand names the agent and
  the step (`orchestrator-understand`, `search-agent`),
- it works out the cost from a price the LangFuse project must hold for the model; the
  records send the cost OpenRouter reported,
- it cannot be told to leave the model calls out, so using it for the steps only would
  record every model call twice.

Five places record instead: the model call function, the recipe tools, the image
function, the search agent and each node of the two graphs. A context variable finds
the current record, so a call made in another task or thread lands under the right
step. What this gives up: a node added later must be wrapped, which a test checks.

**Where the tokens and the cost come from.** From the answer of each model call:
OpenRouter's answer holds the tokens and the cost in US dollars, without being asked
for it. The image API reports the cost of each image. Nothing is estimated from a price
list. When an answer has no cost, the cost of the turn is the sum of the known ones and
is marked "at least".

**How to switch it on.**

1. Create a project in [LangFuse Cloud](https://cloud.langfuse.com) (the free plan is
   enough) and copy its two keys.
2. Put them in `.env` as `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`, and
   `LANGFUSE_BASE_URL` for the US region.
3. Run `.venv/bin/tastyai-chat`. Before the greeting it prints
   `Tracing this session in LangFuse: session <id>`.

With no key set, the command prints nothing about tracing and sends nothing. With keys
the service refuses, or a service that cannot be reached, it prints one line,
`Tracing is off: <why>`, and the conversation goes on. `--metrics` prints what each turn
used, traced or not:

```
[4.2 s | 5 model calls | 9,120 input and 410 output tokens | $0.0011 | 2 tool calls]
```

**What leaves the machine.** With the keys set, the messages, the replies, the prompts,
the tool results and the person's name (with `--user`) are sent to LangFuse and kept
there (30 days on the free plan). `TASTYAI_TRACE_CONTENT=off` sends only the names of
the steps, the models, the tokens, the cost, the times and the statuses. The keys are
never recorded.

**Limits.**

- The graph that LangFuse draws comes from these records, not from LangGraph. A node
  added to a graph later is recorded only once it is wrapped; a test fails until it is.
- The cost depends on OpenRouter reporting it. When it does not, the total says so.
- When the check of the keys fails (a slow network, for example), tracing is off for
  the whole session; the line before the greeting says so.
- Only `tracing.py` imports the LangFuse package, which changes often (two major
  versions in 2026). It sends only the records of `tracing.py`: by default the package
  also sends the spans other libraries make, and the MCP client makes one for each tool
  call, which showed every tool call twice.

**Measured with the real service** (LangFuse Cloud, 2026-12-17). The demo conversation
in Spanish, with `--metrics`:

```
Tracing this session in LangFuse: session 2863b32f86b34e35a408306d52e7d436
[8.0 s | 5 model calls | 12,957 input and 1,045 output tokens | $0.0018 | 1 tool call]
[7.4 s | 5 model calls | 13,717 input and 1,114 output tokens | $0.0019 | 1 tool call]
[3.3 s | 3 model calls | 6,974 input and 561 output tokens | $0.0010 | 1 tool call]
[9.0 s | 3 model calls | 8,981 input and 2,184 output tokens | $0.0100 | 1 tool call | 1 image request]
[session: 4 turns | 27.6 s | 16 model calls | 42,629 input and 4,904 output tokens | $0.0147 | 4 tool calls | 1 image request]
```

| Measure | Result |
|---|---|
| What LangFuse holds | One session, four traces; the tokens and cost of each trace are the ones printed |
| The graph of a search turn | Drawn: start, turn, understand, search, the search agent with its model calls and the `search_recipes` tool, the reply, localize, remember, end |
| Cost shown in LangFuse | The one OpenRouter reported, also for the image model, which LangFuse has no price for |
| Units of the demo conversation | 48 (4 traces, 44 observations): a search turn 12, a comparison 9, a choice 11 |
| Time tracing adds to a turn | None measurable: median 3.9 ms traced, 4.5 ms not, with the scripted model |
| Check of the keys | 1.2 s, while the recipe tools start |
| Sending at the end | 0.31 s |
| Content off | The trace read back holds no message, no reply and no name |

The free plan's 50,000 units a month hold about 4,000 turns like these.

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
| Numbers in a comparison are the catalog's | Values come from `compare_recipes` or `get_recipe`, differences are computed by code, and a model sentence with a digit is replaced |
| Only recipes that were shown are compared | Ids the model names are checked against the recipes shown before any tool is called |
| A comparison does not change the next search | Preferences returned with a comparison are ignored |
| A time the catalog does not know is never shown | Code writes "time not stated"; the model sees "time unknown" and no number for that recipe |
| A quicker option has a time that can be trusted | A search with a time limit returns only recipes with a known time, and the search agent's checks drop any other |
| A comparison costs at most 2 model calls | When the first call needed a retry, the sentences call is skipped and fixed sentences are used |
| A translated reply holds the same facts | Lines, numbers, titles and links are compared with the English reply; a translation that differs is not sent |
| The language of the conversation | Kept in the state by code: an empty or invalid value from the model changes nothing |
| A translation costs at most 2 model calls | Counted apart from the 3 calls of the turn, every attempt included |
| "Something quicker" goes by the fastest recipe shown | Code works out that time and gives it to the model with the state |
| A clarifying question is one question | The reply to a vague request is kept up to its first question mark; what the model wrote after it is not sent |
| An image is made only for a recipe that was chosen and presented | A step of the turn that runs after the full recipe was written out, and nowhere else. No model decides it |
| The description of the picture holds no free text of the recipe | Code writes it from the title, the ingredient names and the detected cuisine. The directions are never sent |
| An image costs at most 2 requests and 60 seconds | Counted by the image function, every attempt included; a paid request is never repeated |
| Only a picture is stored and reported | The answer must be a complete PNG with a shorter side of 512 pixels or more |
| A failed image never changes the reply | The image step writes its own result and nothing else in the state |
| Only named values are remembered | The save takes seven named values from the state and drops anything else it is given. No message is stored |
| What is remembered is what the person stated | Code copies typed values of the state. No model writes or summarizes the memory |
| The person sees what is remembered | Code writes the welcome and the answer to "what do you remember about me?" from the stored values |
| Forgetting deletes | Code deletes every row of the person and drops the restrictions from the session. The model only recognizes the request |
| A recipe from an earlier session is the catalog's | The memory gives its id; the recipe is read with `get_recipe` like any choice |
| The memory never breaks a turn | The store returns a result for every failure, and the save runs after the reply is written |
| One person never gets another's memory | A name holds letters, digits, hyphens and underscores only, and every query is by that name |
| Tracing never changes a conversation | Every call to the tracing package is guarded. A failure is logged once for the turn, the rest of the turn is not sent, and the reply is the same |
| Tokens and cost are the model service's | Read from the answer of each call. Never estimated from a price list: a missing cost makes the total "at least" |
| No key is recorded | Records hold messages, tool arguments and results. The keys go only into request headers, which are never recorded |
| The content can be left out | With `TASTYAI_TRACE_CONTENT=off`, texts and the person's name are removed before anything reaches the tracing package |
| A trace never holds a huge text | Every text is cut at 20,000 characters, with " [cut]" at the end |
| Tracing never makes the person wait | The keys are checked while the recipe tools start, for at most 5 seconds. Traces are sent in the background; at the end the command waits at most 10 seconds |
| A test never sends traces by accident | The command traces only when it makes its own models; a caller that gives models must also give a tracer |
| A step added to a graph is traced | A test compares the nodes of the graph with the steps that are recorded |
| A fact is never left to the judge | The diet, the ingredients to avoid, the time limit, the catalog's numbers and the full recipe are checked in code; the judge scores only quality |
| An untrusted judge decides nothing | The judge scores 16 hand-written examples first; with fewer than 14 in their band its scores are reported and left out of the verdict |
| A judgement that failed is missing, not low | A judge answer that does not match its record twice, or a judge that cannot be reached, is recorded as missing |
| An evaluation never mixes with a person's traces | Its traces are in the LangFuse environment `evaluation`, tagged `eval` and with the run and case ids |
| An evaluation costs at most its cap | What was spent is compared with the cap before each case; at the cap no further case starts |
| No key in a report | The report holds model names, never the environment; a test runs with every key set and looks for them |
| A baseline is a complete, good run | `--write-baseline` is refused after a run of some cases, a capped run, a case that could not finish or a failed rule |

When something fails, the conversation continues: a failed model call is retried once
and then answered with a short apology, output that does not match its record is sent
back to the model once with the reason, and a search that cannot be done is reported
as such. The state is kept in every case.

### Measured with the real models

The live tests ran on `anthropic/claude-haiku-5.5` ($0.10 per million input tokens,
$0.50 per million output tokens on OpenRouter on 2026-12-17). These are the nine tests
in English; the eight in other languages are under [Languages](#languages).

| Live test | Model calls | Input tokens | Output tokens | Cost |
|---|---|---|---|---|
| Search agent, demo request (1 search, then submit) | 2 | 7,364 | 477 | $0.0010 |
| Demo conversation: request, "something quicker", choice | 9 | 29,041 | 1,571 | $0.0037 |
| Four understanding checks (one call each) | 4 | 14,453 | 866 | $0.0019 |
| Conversation with a comparison: request, comparison question | 6 | 17,192 | 963 | $0.0022 |
| Comparing or searching: two follow-up questions | 7 | 18,372 | 1,063 | $0.0024 |
| **All nine tests** | **28** | **86,422** | **4,940** | **$0.0111** |

| One turn | Model calls | Input tokens | Output tokens | Cost |
|---|---|---|---|---|
| Search turn (understand, two search agent steps, sentences) | 4 | 11,870 | 780 | $0.0016 |
| Comparison turn (understand, sentences) | 2 | 5,359 | 348 | $0.0007 |

- **A comparison turn costs less than half a search turn**, because the search agent
  does not run.
- **Every orchestrator call sends about 3,600 input tokens** even for "hello": the
  system prompt, the state and the record it must fill in. The comparison instructions
  added about 700 of them, and the language instructions about 500.
- **Hidden reasoning is off** (`MODEL_REASONING_ENABLED` in `settings.py`). By default
  the model adds about 200 reasoning tokens to every call, and they count as output:
  that was enough to cut a reply off at the 500-token limit, which the first live run
  showed. A reply that is cut off is now sent back to the model, never read as "nothing
  found".

The demo conversation, as the live test printed it (shortened):

```
you> Hi, I'm looking for a low-carb Italian dinner.
tastyai> A low-carb Italian dinner sounds delicious, and there are some lovely options to choose from!
  1. Chicken Parmesan (Low-Carb, Keto) - 42 min, 785.8 kcal and 13.3 g carbs per serving. ...
  2. Chicken & Cabbage Alfredo-Low Carb - 18 min, 364.8 kcal and 7.1 g carbs per serving. ...
  3. Low Carb Lasagna - 90 min, 609.4 kcal and 16.4 g carbs per serving. ...
you> These look good, but I don't have much time. Do you have something quicker?
tastyai> Good call, quicker options are easy to find, and I've picked some that come together fast.
  1. Quick And Easy Chicken Parmesan - 13 min, 159.3 kcal and 5.8 g carbs per serving. ...
  2. Shortcut Fettucini Alfredo - 12 min, 788.9 kcal and 4 g carbs per serving. ...
  3. Pronto Pasta Italiano - 11 min, 1209.9 kcal and 7.4 g carbs per serving. ...
you> I'll take the first one.
tastyai> Quick And Easy Chicken Parmesan
  Total time: 13 min   Servings: 6
  Nutrition per serving (estimate): 159.3 kcal, 10.6 g protein, 5.8 g carbohydrates, 10.3 g fat
  Ingredients: ...   Directions: ...
```

**Before the time rules**, the same question returned a lasagna at 13 minutes that bakes
"until bubbly", a roast beef at 9 minutes that cooks for ten hours, and, after the first
version of the rules, a chicken at 9 minutes whose directions were one note about a
cooking bag. All three now have a correct or an unknown time, and a search with a time
limit no longer returns them. See [Total time, or unknown](#total-time-or-unknown).

What is still wrong in the list above is described under
[Known limitations](#known-limitations):

- **The times are a little low.** Each recipe states one short duration ("cook over low
  flame for 1 minute") and boils its pasta without saying how long.
- **The carbohydrates are too low.** The pasta is listed without a quantity
  ("spaghetti noodles"), so it adds almost nothing to the estimate.

## Evaluation

The evaluation holds a fixed set of conversations with the real assistant, checks every
reply in code, has a second model judge it, records every result as a score on the
LangFuse traces, and compares the run with a saved baseline. It is the regression suite
to run before a change to a prompt or a model goes out.

```bash
.venv/bin/tastyai-eval run                                # every case, with the judge
.venv/bin/tastyai-eval run --cases demo-es,avoid-pt --no-judge
.venv/bin/tastyai-eval calibrate                          # the judge alone, on hand-written examples
.venv/bin/tastyai-eval run --write-baseline               # after a good run of every case
```

`run` prints one line per case as it ends, then a summary and the path of the report:

```text
✓ vegetarian-en  3 turns  rules 12/12  expect 7/7  judge 5.0  $0.006  14.4s
```

It needs `OPENROUTER_API_KEY`. The LangFuse keys are optional: without them the run is
not traced, and everything else is the same.

### The cases

`evals/cases.yaml` holds 20 conversations, 52 turns, in English, Spanish and
Portuguese: the assignment's demo in the three languages, diet restrictions, ingredients
to avoid, a time limit, vague requests, a request nothing fits, comparisons of two and of
three recipes, choosing "the third one", a change of language, a greeting, an off-topic
question, memory across two and three sessions, an image and "show me five". Each
message says what the person states there (a diet, an ingredient to avoid, a time limit)
and what is expected of the turn. A case is added by adding it to the file and to the
baseline.

### The evaluation catalog

`evals/catalog.parquet` holds 600 recipes of the real catalog: the 548 that the cases'
searches find on the full index, and 52 distractors chosen with a fixed seed, balanced by
cuisine and meal type. It is committed (224 KB), so every run, on this machine and in CI,
searches the same recipes, and search results change only when the assistant does. Its
search index is built at the start of the first run, in about a minute, into
`data/evals/index/`. `tastyai-eval build-catalog` writes it again from the full index,
when the pipeline or the searches of the cases change.

### Checked in code

Two kinds of checks run on every turn. A **rule** is a promise the specs make to the
person: one failure makes the run a regression. An **expected behaviour** is what the
model should do: it is compared with the baseline as a pass rate, with a tolerance.

| Rule | Fails when |
|---|---|
| `rule.from_catalog` | a recipe shown, compared or presented is not in the evaluation catalog |
| `rule.diet` | a recipe shown lacks a diet the person stated (vegetarian, low-carb, dairy-free) |
| `rule.avoid` | a recipe shown has an ingredient the person said to avoid (whole word, singular or plural) |
| `rule.max_minutes` | a recipe shown takes longer than the person's limit, or its time is unknown |
| `rule.full_recipe` | a presented recipe misses an ingredient line or a direction of the catalog |
| `rule.numbers` | a number with a unit of time, calories or grams is not a value of a recipe of the turn |
| `rule.limits` | the turn made more model calls than its limits allow |

The rules read what the person stated, not the brief the model wrote: a model that drops
"vegetarian" from its brief shows meat to a vegetarian, and that is what they catch.

| Expected behaviour | Passes when |
|---|---|
| `expect.action` | the turn did what was expected: search, ask, compare, present, answer, memory, decline |
| `expect.recipes` | the number of recipes shown is within the expected range |
| `expect.quicker` | every recipe shown is quicker than the quickest of the previous search |
| `expect.compared`, `expect.chosen` | the recipes compared or presented are those at the positions the person named |
| `expect.remembers`, `expect.lacks`, `expect.forgets` | a later session's search holds, or no longer holds, what was remembered or forgotten |
| `expect.language` | the reply is in the expected language, by a count of common words; it abstains when unsure |

### Judged by a second model

The judge, `openai/gpt-6-luna` by default (`TASTYAI_JUDGE_MODEL` to change it), is of
another family than the assistant, so that it does not favour replies written like its
own; the run warns when both are of one family. It scores each turn from 1 to 5 on up to
four criteria, giving its reason before its score:

| Criterion | What it judges | Judged on |
|---|---|---|
| relevance | the recipes fit what the person asked | turns that show recipes |
| faithfulness | every fact in the reply matches the catalog data | turns that show, compare or present recipes |
| language | the reply is in the person's language and reads naturally | every turn |
| conversation | the reply answers what was asked, with no detour | every turn |

The rubrics, in `src/tastyai/evals/rubrics.py`, say what 1, 3 and 5 mean. The judge is
shown what the case is about, what the person stated, the conversation so far, the reply
and the catalog data of the recipes of the turn. It is never shown the assistant's
prompts or what the checks found. A judgement that cannot be had (an answer that does not
match its record twice, or a service that does not answer) is recorded as missing, never
as a low score.

**Calibration.** Before judging the cases, a run has the judge score 16 hand-written
examples in `evals/calibration.yaml`, a good and a bad reply for each criterion, each
with the band its score must fall in. A bad example is fluent and right on every other
criterion, so only the criterion it tests can score it low. The judge is trusted when 14
of the 16 land in their band. An untrusted judge's scores are reported, and do not
decide a regression.

### In LangFuse

The traces of a run are in the environment `evaluation`, apart from a person's, with the
tags `eval`, `run:<run id>` and `case:<case id>`. Each session of a case is
`eval-<run id>-<case id>-<n>`. Every result is a score:

| Score | On | Value | Comment |
|---|---|---|---|
| `check.<name>` | the trace of the turn | passed or failed | why it failed |
| `judge.<criterion>` | the trace of the turn | 1 to 5 | the judge's reason |
| `case.passed` | each session of the case | passed or failed | the failed rules, or why the case could not finish |
| `case.cost_usd` | each session of the case | the cost of the case | |

The judge's calls are traces named `judge` in the case's session, and the calibration is
its own session, so the cost of judging is on the traces too.

### The report, the baseline and a regression

Each run writes `data/evals/runs/<run id>/`: `report.md` (the verdict, what is worse,
the failed rules with their case, turn, message and reason, the flips, the scores beside
the baseline's, the cost split into the assistant, the judge, the images and the
calibration, then each case turn by turn), `report.json` (the same for programs) and the
memory file of each case. No key is written.

`evals/baseline.json` holds an earlier run of every case. A run is a regression when:

1. a rule failed;
2. the pass rate of the expected behaviour is more than 10 points lower;
3. with a trusted judge and at most a tenth of its judgements missing, the mean of a
   criterion is more than 0.3 lower;
4. the cost is more than 25% higher.

Only the cases of the run are compared, so a run of three cases is compared with those
three. The models answer a little differently each run, hence the tolerances; a rule has
none. Flips (an expected behaviour that passed in the baseline and fails now, or the
reverse) are listed even when they do not make a regression. `--write-baseline` replaces
the baseline only after a run of every case with no failed rule, and is committed with
the change that moved it.

A run stops before its next case once it has spent `--max-cost` ($0.75 by default). The
cases that did not run are listed, and only the rules of an incomplete run count.

| Exit status | When |
|---|---|
| 0 | not a regression |
| 1 | a regression |
| 2 | cannot start: no model key, an invalid cases file, an unknown case, no evaluation catalog |
| 3 | the recipe tools cannot start |
| 5 | the cost cap stopped the run |

### Measured

Two full runs of the 20 cases on 2026-12-18, with `anthropic/claude-haiku-5.5` as the
assistant and `openai/gpt-6-luna` as the judge:

| | Baseline run | Second run |
|---|---|---|
| Cost | $0.132: assistant $0.101, judge $0.013, images $0.016, calibration $0.002 | $0.121 |
| Time | 311 s | 263 s |
| Rules | 167/167 | 167/167 |
| Expected behaviour | 137/141 (97.2%) | 136/140 (97.1%) |
| Relevance, faithfulness, language, conversation | 4.74, 4.33, 4.73, 4.46 | 4.78, 4.44, 4.88, 4.40 |

The judge placed 16 of its 16 calibration examples in their band. The second run is not
a regression against the first, with 6 flips. A run with the diet removed from the
search brief, patched in memory, is a regression: `rule.diet` names the five turns that
showed meat to a vegetarian.

What the runs found:

- **Translations sent in English.** In five turns over three runs (Spanish and
  Portuguese, mostly full recipes), the translation was refused by its number check and
  the reply went out in English. The language check caught each one.
- **"Show me five"** showed three recipes, although the catalog holds 38 quick
  breakfasts.
- **"Something with beef?"** after a list that held one beef recipe gave that recipe's
  details instead of a new search, in one run of three.

### Continuous integration

Two GitHub Actions workflows:

- `.github/workflows/tests.yml` runs the free tests on every push and pull request. It
  uses no secret, installs the CPU build of PyTorch, and caches pip and the embedding
  model.
- `.github/workflows/evaluation.yml` runs the evaluation only when started by hand
  (Actions > Evaluation > Run workflow), optionally for some cases, without the judge or
  with another cost cap. It shows `report.md` on the run's page, keeps the run folder as
  an artifact for 30 days, fails on a regression, and never runs twice at once.

The evaluation workflow reads these repository secrets (Settings > Secrets and
variables > Actions):

| Secret | |
|---|---|
| `OPENROUTER_API_KEY` | required: the run stops at its first step, naming it, when it is missing |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | optional: without them the run is not traced |
| `LANGFUSE_BASE_URL` | optional: `https://us.cloud.langfuse.com` for the US region |

The evaluation is started by hand because each run costs money and most pushes do not
touch a prompt or a model. To run it on the pull requests that change the assistant,
add this line under `on:` in `evaluation.yml`:

```yaml
  pull_request: {paths: ["src/tastyai/agents/**", "src/tastyai/data/settings.py"]}
```

## Tests

```bash
.venv/bin/pytest
```

There are 979 tests, one or more per scenario in the specs. A plain `pytest` runs 955
of them and spends nothing.

- **928 need no dataset and no API key.** These are what CI runs on every push.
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
  - The comparison tests check the text of every kind of answer as pure functions, and
    the conversation with the scripted model and the real recipe tools on the small
    index, so each value in a reply went through the compare tool.
  - The time tests check each duration form and each reason for "unknown" on direction
    text, then unknown time through the search, the three tools, the search agent's
    checks and the replies, with hand-written recipes that have no time.
  - The language tests check the rule that keeps the conversation language and the
    check on translations as pure functions, on hand-written English, Spanish and
    Portuguese text. Whole turns run with the scripted model, which also stands in for
    the translator: a good translation, one that changes a number, one that drops a
    line, one left in English, one cut off, and no answer at all.
  - The image tests replace the image service with a stand-in that records each request
    and gives prepared answers: a picture, an error status, bytes that are not a
    picture, or no answer at all. The pictures are real PNG files built in the test. The
    description is checked as a pure function. Whole turns run with the scripted model
    and a stand-in for the image function, and the terminal command with both.
  - The memory tests use a real memory file in a temporary folder and a clock the test
    sets: the limits, two people, a save that fails half way, a file that is not a
    memory file, one from a newer version, a folder that cannot be written and a file
    another program holds. A test of two sessions creates two conversations on the same
    file, so nothing but the file goes from one to the other. The terminal command is
    run twice in one test.
  - The tracing tests record into a sink that keeps everything, and check the tree of
    each kind of turn, the usage it adds up to, the content left out and no key
    recorded. The sending is tested with the real LangFuse package against a stand-in
    for the service on this machine: it accepts or refuses the keys, answers slowly,
    or goes away in the middle of a session. Nothing leaves the machine.
  - The evaluation tests run the whole evaluation with stand-ins: the scripted model as
    the assistant and as the judge, stand-in recipe tools that can stop in the middle of
    a case, and the stand-in LangFuse service, which receives the scores. Each check gets
    turns written to pass it, to break it and to not apply. The language guess is tested
    on 30 replies in each language. The comparison with the baseline is a table of runs
    that are, and are not, regressions. The two workflows are read as files: their
    triggers, their secrets, their concurrency.
- **27 are marked `full_data`:** they check the real catalog and index (required fields,
  demo coverage, the share of unknown time, the recipes that were wrongly quick, English
  and Spanish queries, filters, lookup by id, search time under 300 ms, a description of
  the picture for each of the 30,000 recipes), and the MCP
  server on the real index (started over stdio, Spanish query,
  median tool search time under 500 ms). They are skipped when `data/` has not been
  built.
- **24 are marked `live`:** they call the real models through OpenRouter and spend
  credit (about seven cents for all of them: $0.050 in model calls and $0.016 for two
  images), so they are skipped unless asked for.
  - One generates a real image of a demo recipe, and the demo conversation in English
    generates the image of the recipe chosen. Both write into a temporary folder.
  - Ten are in English: the demo request for the search agent, the demo conversation
    (request, refinement, choice), a conversation with a comparison question, four
    understanding checks, two checks of the choice between comparing and searching, and
    two sessions of one person: the second session is welcomed with what the first
    learned, searches with it, presents the recipe of last time and then forgets.
  - Nine are in other languages: the demo conversation in Spanish, an ingredient to
    avoid in Portuguese, a change of language in the middle of a conversation, five
    checks of one message each, and a returning person welcomed in Spanish.
  - Three send traces to the real LangFuse service and read them back: one turn with its
    session, tokens and cost; one turn with the content off; and the time tracing adds
    to a turn. They are also skipped when the two LangFuse keys are not set.
  - One evaluates one case with the real judge and reads its scores back from LangFuse,
    with their names, values and reasons (about one cent).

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
  specs/                       Current specs, one folder per capability (nine so far)
  changes/                     Changes in progress
  changes/archive/             Finished changes: proposal, design, tasks, specs
src/tastyai/agents/
  orchestrator.py              The orchestrator: one turn as a graph, the conversation state
  language.py                  The conversation language, the translation step and its check
  image.py                     The image of a chosen recipe: the description, the request, the check
  memory.py                    What is kept about a person between sessions: the SQLite file
  search_agent.py              The search agent: the loop of model and tools
  checks.py                    Code that checks what the search agent's model proposes
  records.py                   Preferences, brief, result and state records
  comparison.py                Comparison questions: which recipes are meant, the text of the answer
  render.py                    Replies written by code: suggestions, the full recipe, the welcome, fixed replies
  prompts.py                   The system prompts
  llm.py                       OpenRouter setup; every model call, counted, logged and recorded
  tracing.py                   The record of each turn, its usage, and the LangFuse sink
  tools.py                     The connection to the recipes MCP server
  cli.py                       The tastyai-chat command
src/tastyai/evals/
  cases.py                     The records of a case, read from evals/cases.yaml
  catalog.py                   The evaluation catalog and its index
  checks.py                    The rules and expected behaviours, checked in code
  language.py                  The language of a reply, by common words
  rubrics.py judge.py          The judge's rubrics, its call and its calibration
  runner.py                    Holds each case with the assistant, then checks and judges it
  report.py                    The report, the comparison with the baseline, the baseline
  cli.py                       The tastyai-eval command
evals/
  cases.yaml                   The 20 conversations of the evaluation
  calibration.yaml             The judge's 16 hand-written examples
  catalog.parquet catalog.json The evaluation catalog: 600 recipes, and how it was built
  baseline.json                The scores of an earlier run, to compare with
.github/workflows/             The free tests on every push; the evaluation, started by hand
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
    timing.py nutrition.py     Time (or unknown), ingredient parsing, grams, servings, nutrition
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
docs/images/                   The example picture shown in this README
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
| `2026-12-16-add-recipe-comparison` | D1 to D12 | 37 |
| `2026-12-16-fix-unreliable-total-time` | D1 to D12 | 62 |
| `2026-12-17-add-language-detection` | D1 to D14 | 65 |
| `2026-12-17-add-recipe-image` | D1 to D16 | 73 |
| `2026-12-17-add-session-memory` | D1 to D19 | 76 |
| `2026-12-17-add-tracing` | D1 to D17 | 66 |
| `2026-12-17-add-evaluation-suite` | D1 to D17 | 57 |

The requirements and their scenarios live in `openspec/specs/`, one folder per
capability: `recipe-catalog`, `recipe-search`, `recipes-mcp`, `recipe-agent`,
`conversation-orchestrator`, `recipe-image`, `session-memory`, `conversation-tracing` and
`conversation-evaluation`.

Every threshold in the code is a named constant in `src/tastyai/data/settings.py` that
points back to its design decision. The dataset commit, the embedding model revision,
the USDA release and the random seed are all pinned there, which is what makes two runs
produce the same catalog.

## Known limitations

- **Nutrition is an estimate.** It depends on the ingredient lines the dataset provides.
  An ingredient with no quantity ("lasagna noodles") or one that is not listed (the
  bread of a sandwich) adds little or nothing, so carbohydrates are understated and a
  recipe can be flagged low-carb when it is not.
- **Servings are mostly estimated.** Only 7% of recipes state them; 89% are derived from
  total weight, which shifts every per-serving number.
- **Labels are imperfect.** Cuisine is right about 84% of the time and meal type about
  72%, which is why neither is used as a hard search filter.
- **Time is estimated from the text, and 15% of recipes have none.** They are never
  returned by a search with a time limit, even when they would be a good answer.
- **A recipe that states some durations but not all is listed too low.** "Brown the beef
  5 minutes; bake until bubbly" gets 5 minutes plus preparation. About 9% of the recipes
  at 30 minutes or less have such a step. A stricter rule was measured and rejected: it
  hid more correct times than wrong ones (design D4 of `fix-unreliable-total-time`).
- **The main-dish rule depends on the meal type label,** which is right about 72% of the
  time. A no-cook sandwich labeled as a dinner loses its time.
- **Qdrant local mode** warns above 20,000 points. Search is well inside the time
  target at 30,000, so it was kept; a larger catalog would need the Qdrant server.
