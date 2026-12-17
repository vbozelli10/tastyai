# Tasks

## 1. Setup (D10, D11)

- [x] 1.1 Add the comparison limits (2 to 5 recipes, 2 model calls) to `settings.py` and verify a unit test reads each value
- [x] 1.2 Create `src/tastyai/agents/comparison.py` and verify `python -c "import tastyai.agents.comparison"` succeeds
- [x] 1.3 Add a `compare` method to the recipe tools, next to `get_recipe`, and verify a test on the small index gets the 20-minute and the 45-minute recipe back with their total times

## 2. Records (D2)

- [x] 2.1 Add the action `compare` and the fields `compare_ids`, `aspect` and `other_aspect` to the understanding record, and verify a unit test builds one and rejects an unknown aspect

## 3. Which recipes are meant (D3) — spec: conversation-orchestrator

- [x] 3.1 Drop ids that are not among the recipes shown, and repeated ids, and verify a unit test for each
- [x] 3.2 Reply that there is nothing to compare when no recipe has been shown, and verify the "Nothing shown yet" scenario passes
- [x] 3.3 Ask which recipes are meant when no id is left or more than 5 are given, and verify the "Not clear which recipes" scenario passes with no tool call
- [x] 3.4 Reply with what can be compared when the aspect is `other`, and verify the "Aspect the catalog does not have" scenario passes with no tool call

## 4. The comparison text (D5) — spec: conversation-orchestrator

- [x] 4.1 Write the total time of each recipe, the fastest and the difference, and verify the "Total time of two recipes" scenario passes
- [x] 4.2 Write calories, carbohydrates and fat with the lowest named, and protein with the highest named, and verify the "Carbohydrates across all suggestions" scenario passes
- [x] 4.3 Say the recipes are the same and name no winner when the best value is shared, and verify the "Same value" scenario passes
- [x] 4.4 List a recipe with unknown nutrition as not available and leave it out of the winner, and verify the "One recipe has unknown nutrition" and "No recipe has known nutrition" scenarios pass
- [x] 4.5 Write servings and the three diet flags for each recipe with no winner, and verify the "Diet flag" scenario passes
- [x] 4.6 Write time, servings and nutrition for each recipe when the aspect is `all`, and verify the "No aspect named" scenario passes
- [x] 4.7 Add the line saying the catalog has total time only for the aspect `prep_time`, and verify the "Preparation time" scenario passes
- [x] 4.8 Write the text for a question about one recipe and verify a unit test gives its title and the value asked about
- [x] 4.9 Format numbers with the function the suggestions use and verify a unit test shows the same figure in a suggestion and in a comparison
- [x] 4.10 Verify that, for time, carbohydrates and calories, the winner in the text equals the one the compare tool names whenever there is no tie

## 5. The compare step in the turn (D1, D4, D8) — spec: conversation-orchestrator

- [x] 5.1 Add the `compare` node and its route to the turn graph, and verify with the scripted model that the "Question about recipes already shown" scenario passes with no search run
- [x] 5.2 Call `compare_recipes` in code for 2 to 5 recipes and verify the "Values match the catalog" scenario passes
- [x] 5.3 Verify with the scripted model that the "By position after a second list", "By title" and "A recipe from an earlier list" scenarios pass
- [x] 5.4 Call `get_recipe` for a question about one recipe and verify the "Calories of one recipe" scenario passes
- [x] 5.5 Ignore the preferences returned for the action `compare` and leave the recipes shown, the latest suggestions and the recipe chosen as they were, and verify the "Refining after a comparison" and "Choosing after a comparison" scenarios pass
- [x] 5.6 Verify the terminal command prints no "searching" line for a comparison

## 6. Prompt and sentences (D2, D6)

- [x] 6.1 Add the action `compare` to the orchestrator's instructions, with the rule that separates comparing from searching, and verify with the scripted model that the "Asking for a different option" scenario still runs a search
- [x] 6.2 Write the opening and closing sentences with one model call that receives the comparison text and the preferences, and verify the reply holds both around the comparison
- [x] 6.3 Replace a sentence that contains a digit with the fixed one and verify a unit test

## 7. Cost and failures (D7, D9) — spec: conversation-orchestrator

- [x] 7.1 Skip the sentences call when the understand step needed its retry, and verify the "Counting calls in a comparison turn" scenario passes with and without a retry
- [x] 7.2 Reply that the comparison could not be made when the tools cannot be reached or return an error, and verify the "Recipe tools unavailable" scenario of "Survives a failed comparison" passes
- [x] 7.3 Use the fixed sentences when the sentences call fails and verify the comparison is still shown

## 8. Live checks with the real models (D12)

Before this group: the OpenRouter API key must be in `.env`. These tasks spend
credit.

- [x] 8.1 Verify the "Comparison in the conversation" scenario passes with the real models on the real index
- [x] 8.2 Verify with the real model that the "Question about recipes already shown" and "Asking for a different option" scenarios pass
- [x] 8.3 Verify the live tests from the agents change still pass with the changed instructions
- [x] 8.4 Record the model calls and tokens used by a comparison turn

## 9. Documentation and final check

- [x] 9.1 Add comparison questions to `README.md`: what can be compared, how a comparison turn works and the tokens measured in 8.4
- [x] 9.2 Run the full test suite without the `live` tests and verify every scenario passes and no existing test fails
- [x] 9.3 Run `openspec validate add-recipe-comparison --strict` and verify it passes

## Workflow follow-up

After every task is ticked: commit the change, then archive it so the new and
changed requirements become part of the `conversation-orchestrator` main spec.