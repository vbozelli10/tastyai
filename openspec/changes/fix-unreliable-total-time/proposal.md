# Proposal

## Why

The live demo conversation showed that "something quicker" returns recipes
that are not quick. The assistant suggested a lasagna at 13 minutes and a
roast beef at 9 minutes. The roast beef cooks for ten hours.

The cause is in the catalog, not in the agents. Total time is the sum of the
durations stated in the directions plus a preparation estimate. When no
duration can be read, the total is the preparation estimate alone, so the
recipe looks like one of the quickest in the catalog:

- 6,982 of the 30,000 recipes (23%) have no duration read from their
  directions. 4,609 of them cook, bake or chill something.
- Of the 414 low-carb Italian dinners listed at 15 minutes or less, 345 have
  no duration read. A search for something quick returns mostly these.
- Some durations are in the text but are not read: "an hour", "1 full hour",
  "l0 hours" (a letter in place of a digit), "11/2 hours" (a lost space).

A time limit is one of the three limits a person can set, and "something
quicker" is one step of the demo conversation. Both depend on a number the
catalog cannot always know.

## What Changes

- Read more of the durations that the directions state: "an hour", "half an
  hour", "15 more minutes", "30 seconds", "a few minutes", digits typed as
  letters, and fractions that lost their space.
- Mark total time as unknown when it cannot be trusted, instead of showing
  the preparation estimate:
  - the directions cook or wait (bake, simmer, chill, marinate) but no
    duration can be read,
  - the directions give a duration without an amount ("several hours"), or
  - the recipe is a main dish and its directions cook nothing, which means
    they are incomplete.
- Any other recipe that only mixes and serves keeps its preparation estimate.
- **BREAKING** A catalog recipe now has total time in minutes *or* a marker
  that says the time is unknown. Until now every recipe had a number.
- A search with a time limit returns only recipes whose time is known.
  A search without a time limit still returns the others.
- The recipe tools report unknown time as unknown. The compare tool leaves
  such a recipe out when it names the fastest one.
- The assistant says "time not stated" for such a recipe, in suggestions, in
  the full recipe and in comparisons. It never shows a number for it.
- The data-quality report gains the share of recipes with a known time.
- No LLM is used. The rules are regular expressions and word lists, as in the
  rest of the pipeline.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `recipe-catalog`: total time may be unknown; more duration forms are read;
  the report lists the share of recipes with a known time.
- `recipe-search`: a time limit excludes recipes with unknown time; results
  say whether the time is known.
- `recipes-mcp`: search, get and compare results say whether the time is
  known; the fastest recipe is chosen among those with a known time.
- `recipe-agent`: a recipe with unknown time never counts as meeting a time
  limit, and a time limit is not loosened to fit it.
- `conversation-orchestrator`: replies state "time not stated" for such a
  recipe; a comparison of time leaves it out of the result.

## Impact

- **Code:** `data/enrich/timing.py`, `data/keywords.py`, the enrich, select
  and report stages, `data/search.py`, the MCP records and the compare rule,
  and the agents' records, replies and comparison text.
- **Data:** the catalog and the search index are rebuilt (`enrich`, `select`,
  `index`, `report`: about 25 minutes, no cost). The same 30,000 recipes are
  expected, because the selection does not use time.
- **Catalog:** about 15% of the recipes get "time unknown" and about 10% get a
  longer, more accurate time. Fewer recipes pass a time limit.
- **Other changes:** builds on `add-recipe-comparison`, which is implemented
  but not archived yet. This change adds requirements to
  `conversation-orchestrator` and modifies none of that change's.
- **Not fixed here:** a recipe that states some durations but not all still
  gets a total that is too low. Nutrition estimates from ingredient lines
  without a quantity ("lasagna noodles") are a separate problem.
