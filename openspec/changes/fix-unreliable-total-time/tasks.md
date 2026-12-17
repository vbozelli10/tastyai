# Tasks

## 1. Setup (D2, D3, D10)

- [x] 1.1 Add the minutes counted for "a few minutes" and the default limit for "something quicker" to `settings.py` and verify a unit test reads each value
- [x] 1.2 Add the list of cooking and waiting words to `keywords.py` and verify a unit test finds "bake" and "chill" and does not find "cooked chicken" or "brown sugar"

## 2. Reading durations (D3) — spec: recipe-catalog

- [x] 2.1 Scenarios "Several stated durations" and "Duration in hours": verify the existing tests still pass
- [x] 2.2 Scenario "Duration without a digit": "bake at 350 degrees for an hour" gives 60 minutes or more, and "half an hour" gives 30
- [x] 2.3 Scenario "A word between the number and the unit": "bake 30 minutes" and "bake 15 more minutes" give 45 minutes or more
- [x] 2.4 Scenario "A digit typed as a letter": "Cook at least l0 hours" gives 600 minutes or more
- [x] 2.5 Scenario "A fraction that lost its space": "simmer for about 11/2 hours" gives between 90 and 119 minutes, and "bake 15/20 minutes" counts 20
- [x] 2.6 Scenario "A few minutes": "saute the onion for a few minutes" gives a known time
- [x] 2.7 Scenario "Days are not cooking time": "bake 20 minutes" and "keeps for up to 3 days" give less than 60 minutes
- [x] 2.8 Verify a temperature or a quantity is not read as a duration ("350 degrees", "2 cups") and that "30 seconds" counts as half a minute

## 3. Marking time unknown (D1, D2, D5) — spec: recipe-catalog

- [x] 3.1 Scenario "Cooking with no duration": "Layer the noodles and the sauce. Bake until bubbly." is unknown
- [x] 3.2 Scenario "Waiting with no duration": "Mix all ingredients. Chill before serving." is unknown
- [x] 3.3 Scenario "Duration without an amount": "Brown the beef for 5 minutes. Simmer several hours." is unknown
- [x] 3.4 Scenario "Nothing to cook": "Mix all ingredients together and serve." is known and 30 minutes or less
- [x] 3.5 Scenario "An ingredient that was cooked before": "Mix the cooked chicken with the brown sugar and the mayonnaise." is known
- [x] 3.6 Scenario "Cookware with no duration": add cookware and "cooking", "baking", "boiling", "frying" to the word list, and verify "pour into a greased 9x13-inch pan" is unknown while "cooked chicken" is still not cooking
- [x] 3.7 Scenario "A main dish with nothing to cook": a dinner with "Beat 2 eggs and mix into cottage cheese. Set aside." is unknown, with its own reason
- [x] 3.8 Scenario "A salad with nothing to cook": a salad with "Combine all ingredients and toss with the dressing." keeps its preparation estimate
- [x] 3.9 Apply the main-dish rule in the enrich stage after the meal type is set, and verify on the fixture catalog that no dinner has the preparation estimate as its source

## 4. Catalog fields, description and report (D1, D7) — spec: recipe-catalog

- [x] 4.1 Add `time_known` to the enrich stage and the catalog columns, with `total_minutes` empty when it is false
- [x] 4.2 Scenario "Time is a number or unknown": on the fixture catalog, every recipe has `time_known`, and `total_minutes` is set exactly when it is true
- [x] 4.3 Scenario "Any catalog recipe": update the test so that every other field is still present and not empty
- [x] 4.4 Leave "ready in about N minutes" out of the description for unknown time and verify a unit test for both cases
- [x] 4.5 Verify the demo coverage check counts only recipes with a known time as quick
- [x] 4.6 Scenario "Share of known time": the report lists the percentage with a known time and the count for each reason
- [x] 4.7 Scenario "Re-run": verify the pipeline still produces the same catalog twice on the fixture

## 5. Search (D6) — spec: recipe-search

- [x] 5.1 Add recipes with unknown time to the hand-written rows of the small index
- [x] 5.2 Scenario "Unknown time and a time limit": the best match with unknown time is not returned, and every result has a known time
- [x] 5.3 Scenario "Unknown time and no time limit": the same recipe is returned
- [x] 5.4 Scenario "A result with unknown time": the result says the time is unknown and holds no minutes
- [x] 5.5 Scenarios "Maximum time", "Diet flag" and "Comparing two results": verify the existing tests still pass

## 6. Recipe tools (D8) — spec: recipes-mcp

- [x] 6.1 Add `time_known` to the three records and let `total_minutes` be empty, and verify the output schema of each tool shows it
- [x] 6.2 Scenario "A recipe with unknown time" (search): the field is false and the total time is empty
- [x] 6.3 Scenario "A recipe with unknown time" (compare): the 45-minute recipe is named as the fastest and the other is reported as unknown
- [x] 6.4 Scenario "No recipe with a known time": no recipe is named as the fastest and the rest of the comparison is returned
- [x] 6.5 Scenarios "Reading a field", "Two recipes", "A recipe with unknown nutrition" and "One id is not in the catalog": verify the existing tests still pass
- [x] 6.6 Verify the get tool returns a recipe with unknown time, with its ingredients and directions

## 7. Search agent (D10) — spec: recipe-agent

- [x] 7.1 Let the agent's recipe record hold unknown time
- [x] 7.2 Scenario "The model proposes a recipe with unknown time": with a 30-minute limit, the result holds the 20-minute recipe only
- [x] 7.3 Scenario "Only recipes with unknown time were proposed": the result says nothing was found and reports no loosened limit
- [x] 7.4 Scenario "No time limit in the brief": the result holds the recipe with its time marked unknown

## 8. Replies and comparison (D9, D10) — spec: conversation-orchestrator

- [x] 8.1 Scenario "A suggestion with unknown time": its line says "time not stated" and holds no minutes
- [x] 8.2 Scenario "The full recipe": the full recipe says the total time is not stated in the recipe
- [x] 8.3 Scenario "Comparing time when one is unknown": the reply gives the two known times, names the faster and says the third is not stated
- [x] 8.4 Scenario "Comparing time when none is known": the reply says both are not stated and names neither
- [x] 8.5 Scenario "Asking for the time of one recipe": the reply says its time is not stated in the recipe
- [x] 8.6 Verify a comparison of all values lists "time not stated" for a recipe with unknown time and still compares its nutrition
- [x] 8.7 Show "time unknown" in the list of recipes the model sees, and tell the model how to set the limit for "something quicker" when a time is unknown
- [x] 8.8 Scenario "Something quicker": every recipe in the new list has a known time at or under the limit
- [x] 8.9 Scenario "Something quicker after suggestions with unknown time": a search runs with a time limit and every recipe in the new list has a known time

## 9. Rebuild the catalog (D11) — spec: recipe-catalog, recipe-search

- [x] 9.1 Copy the current catalog, then run `tastyai-data run enrich select index report`
- [x] 9.2 Verify the new catalog holds the same 30,000 ids as the copy
- [x] 9.3 Verify "Quick And Easy Lasagna" (the 13-minute one) and "Italian Chicken" (the 9-minute one) have unknown time and "Italian Roast Beef Sandwiches" has 600 minutes or more
- [x] 9.4 Verify between 10% and 20% of the catalog has unknown time, no dinner has the preparation estimate as its source, and record the share for each reason
- [x] 9.5 Scenario "Demo coverage check": the catalog still has 20 or more low-carb Italian dinners, 5 or more of them at 30 minutes or less with a known time
- [x] 9.6 On the full index, verify a search for a quick low-carb Italian dinner with a 20-minute limit returns only recipes with a known time
- [x] 9.7 Run the `full_data` tests and verify they pass

## 10. Checks with the real models

- [x] 10.1 Scenario "Something quicker with the real models": every recipe suggested in reply has a known time
- [x] 10.2 Run all live tests and record the calls, tokens and cost

## 11. Documentation and final checks

- [x] 11.1 Update the README: how time is estimated, when it is unknown, the measured shares, the demo conversation and the known limitations
- [x] 11.2 Run the full test suite without the live tests and verify nothing fails
- [x] 11.3 Run `openspec validate fix-unreliable-total-time --strict` and verify it passes
