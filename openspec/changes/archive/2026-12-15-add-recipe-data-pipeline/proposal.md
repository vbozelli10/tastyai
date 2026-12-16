# Proposal

## Why

TastyAI's assistant must recommend recipes from the RecipeNLG dataset, but the
raw data cannot be searched as-is: 2.23 million recipes in a 2.3 GB file, with
duplicates, broken text (store ads, ingredient lines and steps split in the
wrong place, brand names), and none of the fields users filter on: cooking
time, nutrition, cuisine or diet. Every other part of the system depends on a
clean, complete, searchable recipe catalog, so it is built first.

## What Changes

- Read the raw dataset in chunks and convert the list columns (ingredients,
  steps, ingredient names) from text into real lists.
- Remove recipes that are incomplete or broken, and fix recurring text problems
  in the ones that remain.
- Remove duplicate recipes.
- Keep a balanced subset of tens of thousands of recipes instead of all 2.23
  million, to control indexing time and cost as the brief requires.
- Add the missing fields without any LLM: estimated cooking time, servings,
  nutrition per serving, diet flags (low-carb, vegetarian, dairy-free),
  cuisine, meal type and a short description.
- Mark a field as unknown when it cannot be calculated, instead of guessing.
- Build a semantic search index that also filters on time, nutrition and
  diet flags.
- Produce a data-quality report: row counts after each step, how often each
  field could be filled in, and label accuracy on a hand-labeled sample.

Out of scope for this change: agents, the MCP server, the chat interface,
memory, image generation and conversation evaluations. Each is a later change.

## Capabilities

### New Capabilities
- `recipe-catalog`: the cleaned, deduplicated set of recipes and the fields
  every recipe is guaranteed to have.
- `recipe-search`: finding recipes by meaning, combined with hard limits on
  time, nutrition and diet.

### Modified Capabilities
None. This is the first change.

## Impact

- New code: the data pipeline (read, clean, fill in fields, index) and its tests.
- New dependencies: a dataframe library, an ingredient parser, a local
  embedding model, a local vector database, and the USDA FoodData Central
  nutrition data.
- Disk: the raw file (2.3 GB, not committed) and an index of roughly
  100–200 MB.
- Cost: no OpenRouter spending. The pipeline uses no LLM, so it is free to
  re-run and its output is the same on every run.
- Later changes (the recipes MCP server and the search agent) will depend on
  `recipe-search`.