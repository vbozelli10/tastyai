# Design

## Context

See proposal.md for why this change exists. The facts that shape the approach:

- **Input:** one CSV file of 2.3 GB with 2,231,142 rows. The `ingredients`,
  `directions` and `NER` columns hold lists encoded as JSON text. The first
  column is a row index with an empty header. Sources: "Gathered" (1.64M) and
  "Recipes1M" (588K).
- **Quality problems found by sampling:** broken title capitalization and stray
  spaces, store ads and brand names inside ingredients, ingredient lines and
  steps split in the wrong place, wrong entries in `NER` ("pound"), mixed units
  and temperature formats, extreme lengths, near-duplicates across websites.
- **Machine:** a 16 GB Apple Silicon laptop with no Docker. The pipeline must
  run locally in well under an hour.
- **Constraint:** no LLM in this pipeline. It is free to re-run and gives the
  same output on every run.

## Goals / Non-Goals

**Goals:**
- Produce a catalog of about 30,000 recipes that meets the `recipe-catalog` spec.
- Build a search index that meets the `recipe-search` spec, including Spanish
  queries against English recipes.
- Make every stage re-runnable on its own, with its output saved to disk.

**Non-Goals:**
- Exact nutrition. Values are estimates for comparing recipes, not dietary advice.
- Translating the catalog. Recipes stay in English, and translation happens when
  a recipe is shown (a later change).
- Processing all 2.23 million recipes beyond cheap cleaning.

## Decisions

### D1. Pipeline in stages, with saved intermediate files
Stages: read → clean → deduplicate → pre-select a pool → fill in fields →
final selection → index → report. Each stage writes a Parquet file to
`data/interim/`.
- **Why:** expensive stages (parsing ingredients, embeddings) don't re-run when a
  later stage changes, and each stage can be tested on its own.
- **Alternative rejected:** one script from start to finish. Every fix would
  re-run everything.

### D2. Reading the 2.3 GB file: polars with lazy, streaming execution
Read lazily, rename the empty index column to `raw_id`, decode the JSON list
columns, and drop the `NER` column after deduplication.
- **Why:** polars processes the file in batches without loading it all into
  memory, and is much faster than pandas for this.
- **Alternative rejected:** pandas with `chunksize`. It works, but it's slower
  and needs more code to manage the chunks.

### D3. Stable recipe ids
Id = `rnlg-<raw_id>`.
- **Why:** every catalog recipe can be traced back to its raw row, and ids don't
  change between runs, which reproducible output requires.

### D4. Cleaning rules (applied to all ~2.2M rows; they're cheap)
- **Exclude** (spec values): empty title, fewer than 3 ingredients, under 50
  characters of directions in total, and also more than 60 ingredients or over
  10,000 characters of directions (almost always scraping errors).
- **Titles:** trim spaces, fix capitalization after apostrophes (`'S` → `'s`),
  add a space before "(" .
- **Store ads:** remove text matching a store name followed by a price
  (`$x.xx`) and a "thru <date>" pattern.
- **Brand names:** remove words written entirely in capitals, keeping a short
  allow-list of units and abbreviations. "KNOX Unflavored Gelatine" becomes
  "Unflavored Gelatine".
- **Split ingredient lines:** merge a line that holds only a quantity and unit
  with the next line.
- **Split steps:** merge a step that ends in an abbreviation (for example "qt.",
  "min.", "oz.") or starts in lowercase with the step before it.
- **Alternative rejected:** fixing every row in full detail. Text fixes that
  only matter for display are applied after final selection, to save time.

### D5. Deduplication key
Key = normalized title (lowercase, no punctuation, words like "recipe" removed)
+ the sorted, lowercase set of `NER` ingredient names. When several recipes share
a key, keep the one with the most complete directions.
- **Why:** the same recipe copied across sites keeps its title and ingredients
  even when the wording of the steps changes.
- **Alternative rejected:** comparing embeddings to find near-duplicates. Better
  recall, but it needs embeddings for all 2.2M rows, which the brief warns against.

### D6. Two-step selection: a 60,000 pool, then a final 30,000
1. **Pool (cheap):** guess cuisine and meal type from keywords in titles and
   ingredients, then take a stratified random sample of 60,000 with a fixed
   seed. Keyword-matched Italian, low-carb-style and quick recipes are always
   included, so the demo is covered.
2. **Final (after fields are filled in):** pick 30,000 with caps per cuisine
   and meal type, then check the "demo coverage" requirement and top up from the
   pool if it fails.
- **Why:** filling in fields and embeddings are the expensive steps, so they
  run only on the pool. A balanced subset avoids a catalog of 40% desserts,
  which is roughly what the raw data looks like.
- **Alternative rejected:** a purely random 30,000. Simpler, but it can't
  guarantee the demo scenario.

### D7. Estimated time: rules over the directions
Total = sum of the durations found in the directions + preparation estimate.
- **Durations:** find "N minutes/min/hours/hr", take the upper end of ranges
  ("10-15 minutes" → 15), and count "overnight" as 480 minutes. When steps run
  in parallel (for example "meanwhile"), don't add that duration.
- **Preparation:** 5 minutes + 1 minute per ingredient, capped at 30.
- **Why:** clear and testable. The spec only requires the total to be at least
  the stated durations.
- **Alternative rejected:** the LLM estimates (ruled out for this pipeline).

### D8. Servings
Find "serves N", "yields N servings" or "makes N servings" in the directions.
Otherwise use total weight (from D9) ÷ 400 g, rounded and kept between 1 and 12.
If weight is unknown, use 4.

### D9. Nutrition: ingredient parser + USDA FoodData Central
1. **Parse** each ingredient line into amount, unit and food name with
   `ingredient-parser-nlp`.
2. **Match** the food name to a USDA food (SR Legacy + Foundation Foods) using
   a mapping table for the ~1,500 most frequent ingredient names, which cover
   most ingredient occurrences. The table is generated by embedding similarity
   between names and USDA descriptions, and the top 200 entries are checked by hand.
3. **Convert** to grams using USDA's portion weights ("1 cup", "1 large"), or a
   small table of densities for common units.
4. **Total** per recipe, then divide by servings. If fewer than 70% of the
   ingredients match, mark nutrition unknown (spec).
- **Why:** free, works offline, can be cited as a source, and gives the same
  result every run.
- **Alternatives rejected:** a nutrition API such as Edamam (rate limits, a key,
  external dependency); asking the LLM (ruled out).

### D10. Diet flags
- **Low-carb:** nutrition known and ≤ 20 g of carbohydrates per serving.
- **Vegetarian:** no ingredient matches a list of meat, poultry, fish and
  seafood terms, including broths and stocks made from them.
- **Dairy-free:** no ingredient matches a list of dairy terms, ignoring dairy-free
  substitutes ("almond milk", "dairy-free cheese").
- **Why:** keyword lists are easy to check and test. A false "vegetarian" is
  worse than a missing one, so the rules lean strict.

### D11. Cuisine and meal type: keywords + embedding similarity
Score each recipe two ways:
1. **Keyword rules:** for example "lasagna", "risotto", "pesto" → Italian;
   "cookies", "cake" → dessert. A title hit counts double an ingredient hit.
   Phrases that contain a cuisine word but don't point to that cuisine are
   ignored: "fruit pizza", "spaghetti squash", "French toast", "French fries",
   "Greek yogurt".
2. **Embedding similarity** between the recipe and short label descriptions, such
   as "an Italian dish".

Combine the two scores and take the best label if it reaches a threshold.
- **Cuisine below the threshold defaults to "american".** The dataset comes from
  US home-cooking sites, and the hand-labeled sample showed that recipes with no
  clear cuisine are American. With "other" as the fallback, cuisine accuracy on
  that sample was 45%; with the American default it was 84%.
- **`cuisine_source` records how the label was set:** "scored" when it reached
  the threshold, "default" otherwise. The short description (D12) only names the
  cuisine when it was scored.
- **Meal type below the threshold is "other".**
- **Cuisine is a soft label:** it isn't used as a search filter. Meaning-based
  search already understands "Italian", and wrong labels would wrongly remove
  results. Hard filters are kept for numbers and diet flags.
- **Accuracy is measured** on 100 hand-labeled recipes and shown in the
  data-quality report. The cuisine threshold and the ignored phrases were tuned on
  that same sample, so the cuisine figure is optimistic for other recipes.

### D12. Short description: a template
"<Cuisine> <meal type> made with <top 3 ingredients>, cooked <method> in about
<time> minutes." Method (skillet, oven, slow cooker, grill, no-cook) comes from
keywords in the directions. Recipes whose cuisine is the default
(`cuisine_source` = "default") leave out the cuisine.

### D13. Embeddings: local `BAAI/bge-m3`, pinned to a fixed version
Embedded text = title + description + main ingredients. 1024 dimensions, cosine
similarity, run on the laptop's GPU (MPS).
- **Why:** free, and multilingual, so a Spanish query matches English recipes
  without translating first (spec: "Spanish query against an English catalog").
- **Alternatives rejected:** `multilingual-e5-small` (faster but less accurate;
  kept as a fallback); a paid embedding API (cost, and OpenRouter has no
  embedding models).

### D14. Storage: a Parquet catalog + Qdrant in local mode
`data/catalog/recipes.parquet` is the source of truth. A Qdrant collection is
built from it, holding the vector plus the full record, with the time,
nutrition and diet fields used as filters.
- **Why:** Qdrant combines search by meaning with filters in a single query,
  and local mode needs no Docker. The Parquet file makes tests and the report easy.
- **Alternatives rejected:** Pinecone (a cloud account, network latency); Chroma
  (weaker filtering); pgvector (needs a Postgres server).

### D15. Reproducibility
Fixed dataset version (pinned commit), fixed embedding-model version, fixed
random seed, results sorted by id before writing. A test runs the pipeline twice
on a 1,000-row sample and compares the output (spec requirement).

## Risks / Trade-offs

- **Nutrition estimates are rough** (unit conversion, unmatched ingredients)
  → mark unknown below 70% coverage, show values as estimates, and spot-check
  20 recipes by hand.
- **Too few low-carb recipes have known nutrition,** so demo coverage fails
  → D6 tops up from the pool; if that's still not enough, expand the hand-checked
  USDA mapping.
- **Cuisine labels will sometimes be wrong** → cuisine is a soft label, never a
  filter, and its accuracy is measured and reported.
- **Ingredient parsing is slow on ~540,000 lines** (60,000 recipes × ~9)
  → run it only on the pool, in parallel, and save the results (D1).
- **Qdrant local mode is meant for small collections** and slows down at tens of
  thousands of points → measure search time; if too slow, run the Qdrant server
  binary (no Docker needed) with the same client code.
- **Removing words in capitals can delete real words** ("BBQ") → keep an
  allow-list and add a test for it.
- **RecipeNLG is distributed for non-commercial research use** → acceptable for
  this exercise; noted in the architecture document.

## Open Questions

- The exact cuisine list (fixed at about 12 plus "other"), chosen after looking
  at the keyword-match counts.
- The constants in the preparation-time estimate (D7), to be tuned on a few
  hand-timed recipes.