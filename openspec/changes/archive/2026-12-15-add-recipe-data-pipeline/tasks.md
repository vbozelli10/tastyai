# Tasks

## 1. Project setup

- [x] 1.1 Create `pyproject.toml` for Python 3.12 with the pipeline dependencies (polars, ingredient-parser-nlp, sentence-transformers, qdrant-client, pytest) and verify they install in a fresh virtual environment
- [x] 1.2 Create the package layout `src/tastyai/data/` with one module per stage (read, clean, dedupe, pool, enrich, select, index, report) and verify `python -c "import tastyai.data"` succeeds
- [x] 1.3 Add a settings module holding the pinned dataset commit, the pinned embedding-model version, the random seed and all thresholds from design.md, and verify a unit test reads each value
- [x] 1.4 Add a command-line entry point that runs one named stage or all stages in order, and verify `--help` lists every stage
- [x] 1.5 Configure pytest and verify `pytest` runs with zero failures

## 2. Test fixture

- [x] 2.1 Extract a 1,000-row sample from the raw CSV into `tests/fixtures/raw_sample.csv` and verify it parses with the same columns as the raw file
- [x] 2.2 Add hand-written rows to the fixture for every spec scenario (2-ingredient recipe, empty title, "Jewell Ball'S Chicken  ", the Safeway ad, "1 pound" + "sausage", "Stand peppers in 2-qt." + "baking dish.", duplicate and same-title Cacciatore recipes) and verify each is present by a fixture test

## 3. Reading the raw file (D2, D3)

- [x] 3.1 Implement the read stage: lazy streaming read, rename the empty index column to `raw_id`, decode the JSON list columns, assign ids `rnlg-<raw_id>`, write `data/interim/raw.parquet`, and verify with a fixture test that list columns are real lists and ids are unique
- [x] 3.2 Run the read stage on the full file and verify it reports 2,231,142 rows without running out of memory

## 4. Cleaning (D4) — spec: recipe-catalog

- [x] 4.1 Implement the exclusion rules (empty title, fewer than 3 ingredients, under 50 characters of directions, over 60 ingredients, over 10,000 characters) and verify the three "Exclude incomplete recipes" scenarios pass as tests
- [x] 4.2 Implement title cleaning and verify the "Stray spaces and broken capitalization" scenario passes
- [x] 4.3 Implement store-ad removal and verify the "Price promotion inside an ingredient" scenario passes
- [x] 4.4 Implement brand-name removal with an allow-list and verify "KNOX Unflavored Gelatine" becomes "Unflavored Gelatine" while "BBQ" is kept
- [x] 4.5 Implement rejoining of split ingredient lines and verify the "Quantity separated from its ingredient" scenario passes
- [x] 4.6 Implement rejoining of split direction steps and verify the "Step cut after an abbreviation" scenario passes
- [x] 4.7 Write `data/interim/clean.parquet` and verify the stage logs the number of rows removed by each rule

## 5. Deduplication (D5) — spec: recipe-catalog

- [x] 5.1 Implement the deduplication key (normalized title + sorted ingredient names) and keep the recipe with the most complete directions, and verify the "Same recipe from two websites" and "Same title, different recipe" scenarios pass
- [x] 5.2 Run deduplication on the full cleaned data and verify the duplicate count is logged

## 6. Candidate pool (D6, step 1)

- [x] 6.1 Implement keyword-based cuisine and meal-type guesses for pool selection and verify "Zucchini Lasagna" is guessed as Italian and "No-Bake Nut Cookies" as dessert
- [x] 6.2 Implement a stratified 60,000-recipe sample with the fixed seed that always includes keyword-matched Italian, low-carb-style and quick recipes, and verify two runs select identical ids

## 7. Time and servings (D7, D8)

- [x] 7.1 Implement duration extraction (minutes, hours, ranges, "overnight", ignoring "meanwhile" steps) and verify the "Several stated durations" and "Duration in hours" scenarios pass
- [x] 7.2 Implement the preparation estimate and total time and verify every pool recipe gets a positive total
- [x] 7.3 Implement servings detection with the weight-based and default fallbacks and verify "Yields 6 servings" gives 6 and a recipe with no statement gets a value between 1 and 12

## 8. Nutrition (D9)

- [x] 8.1 Download USDA FoodData Central (SR Legacy and Foundation Foods) into `data/usda/` and verify the food, nutrient and portion tables load
- [x] 8.2 Parse every pool ingredient line into amount, unit and food name, save the result, and verify parsing "1 c. firmly packed brown sugar" gives amount 1, unit cup, food brown sugar
- [x] 8.3 Generate the mapping table from the ~1,500 most frequent food names to USDA foods by embedding similarity, and verify it reports what share of all ingredient occurrences it covers
- [x] 8.4 (manual) Check the top 200 mappings by hand and correct the wrong ones in the mapping file
- [x] 8.5 Implement conversion to grams using USDA portion weights and the density table, and verify "1 cup sugar" converts to about 200 g
- [x] 8.6 Implement per-serving totals for calories, protein, carbohydrates and fat with the 70% unknown rule, and verify the "Most ingredients unmatched" scenario passes

## 9. Diet flags (D10)

- [x] 9.1 Implement the low-carb flag and verify the "Under the threshold", "Over the threshold" and "Nutrition unknown" scenarios pass
- [x] 9.2 Implement the vegetarian flag and verify the "Meat-based broth" scenario passes
- [x] 9.3 Implement the dairy-free flag and verify "butter" makes a recipe not dairy-free while "almond milk" does not

## 10. Cuisine, meal type and description (D11, D12)

- [x] 10.1 Implement combined keyword and embedding-similarity labeling with the "other" fallback, and verify a test recipe with clear Italian ingredients is labeled Italian
- [x] 10.2 (manual) Hand-label cuisine and meal type for 100 random pool recipes in `tests/fixtures/labels.csv`
- [x] 10.3 Measure label accuracy against the hand-labeled sample and verify the result is written for the report
- [x] 10.4 Implement the description template with the cooking-method keywords and verify a slow-cooker recipe's description says "slow cooker"

## 11. Final selection (D6, step 2) — spec: recipe-catalog

- [x] 11.1 Implement selection of 30,000 recipes with caps per cuisine and meal type and top-up from the pool, write `data/catalog/recipes.parquet`, and verify the "Demo coverage check" scenario passes
- [x] 11.2 Verify every catalog recipe has every guaranteed field (the "Any catalog recipe" scenario)

## 12. Search index (D13, D14) — spec: recipe-search

- [x] 12.1 Build the embedding text (title + description + main ingredients), embed the catalog with the pinned bge-m3 version, and verify vectors have 1024 dimensions
- [x] 12.2 Create the Qdrant local collection with the full record and filter fields, and verify the point count equals the catalog count
- [x] 12.3 Implement search with query text, filters and limit, and verify the "English query" and "Spanish query against an English catalog" scenarios pass
- [x] 12.4 Verify the "Maximum time", "Diet flag", "Impossible filters" and "Limit of 3" scenarios pass
- [x] 12.5 Verify search results contain every field required by "Results support comparison"
- [x] 12.6 Implement get-by-id and verify the "Unknown id" scenario passes
- [x] 12.7 Measure search time over 50 queries and verify the median is under 300 ms, or record the switch to the Qdrant server binary in design.md

## 13. Report and reproducibility (D15)

- [x] 13.1 Implement the data-quality report (counts after each stage, share of known values per field, label accuracy) as `data/catalog/quality_report.md` and verify the "Report after a run" scenario passes
- [x] 13.2 Add a test that runs the whole pipeline twice on the fixture and verify both outputs are identical (the "Re-run" scenario)

## 14. End-to-end check

- [x] 14.1 Run every stage on the full dataset and verify it finishes in under one hour
- [x] 14.2 Run the full test suite and verify every spec scenario passes
- [x] 14.3 Run `openspec validate add-recipe-data-pipeline --strict` and verify it passes

## Workflow follow-up

- Commit the finished change.
- Archive the change so `recipe-catalog` and `recipe-search` move into `openspec/specs/`.
- Commit the archive.