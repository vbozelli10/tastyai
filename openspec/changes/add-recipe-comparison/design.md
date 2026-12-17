# Design

## Context

See proposal.md for why this change exists. The facts that shape the approach:

- **What exists:** the orchestrator's turn is a fixed graph: understand, then
  respond, search or present. The understand step is one model call that
  returns a typed record with the action.
- **The state already lists the recipes shown:** every recipe suggested so
  far, and the ids of the latest suggestions in order. The understand step
  sees them with their position, id and title.
- **The compare tool exists:** `compare_recipes` takes 2 to 5 ids and returns
  time, servings, nutrition and diet flags for each, plus the fastest recipe
  and the ones with the fewest carbohydrates and calories. On a tie it names
  the recipe given first. A recipe with unknown nutrition is left out of the
  nutrition results. An unknown id gives an error and no comparison.
- **The catalog has total time only.** There is no separate preparation time.
- **The rule from the agents change still holds:** the model writes sentences,
  code writes facts.
- **A turn may use at most 3 model calls.** That limit includes one retry when
  the structured output is invalid.

## Goals / Non-Goals

**Goals:**
- Comparison questions answered inside the conversation, as the
  `conversation-orchestrator` spec now requires.
- Numbers in a comparison that are always right, whatever the model writes.
- A comparison turn that is cheaper than a search turn.
- No change to how searching, refining and choosing work.

**Non-Goals:**
- Comparing recipes that were not shown in the conversation.
- Comparing by ingredients, directions, taste, difficulty or price.
- New abilities in `recipes-mcp`.
- Language detection, images, memory across sessions, tracing and evaluation.

## Decisions

### D1. Comparing is a step in the turn, not an agent
The turn graph gains one node, `compare`, next to respond, search and present.
The understand step routes to it with a new action, `compare`.
- **Why a step:** once the recipes and the aspect are known, the work is one
  fixed tool call and some formatting. Nothing has to be tried, looked at and
  tried again, so there is nothing for an agent to decide.
- **Alternatives rejected:**
  - Giving the question to the search agent. Its job is to find recipes, it
    does not know what was shown, and it would spend several model calls.
  - A third agent for comparison. It would be an agent with one possible
    step.

### D2. The understand step says which recipes and which aspect
The record the understand step returns gains three fields, used only for the
action `compare`:
- `compare_ids`: the ids of the recipes the question is about, taken from the
  recipes shown. Empty when the model cannot tell.
- `aspect`: one of `time`, `prep_time`, `servings`, `calories`, `protein`,
  `carbs`, `fat`, `low_carb`, `vegetarian`, `dairy_free`, `all` or `other`.
- `other_aspect`: for `other`, the thing asked about in one or two words
  ("taste").
The prompt tells the model how to choose between searching and comparing:
asking for a different or new option is a search; asking about recipes
already shown is a comparison.
- **Why the model resolves the references:** "the first", "the lasagna" and
  "these" are language, and the model already sees the list with positions
  and titles. No extra model call is needed.
- **Alternative rejected:** finding positions in code by looking for words
  like "first" and "second". It fails for titles and for other languages.

### D3. Code checks the recipes before any tool call
What the model returns is checked in code:
- An id that is not among the recipes shown is dropped, and so is a repeat.
- No recipe shown in the conversation: a fixed reply says there is nothing to
  compare yet and offers to find recipes.
- No id left, or more than 5: a fixed reply asks which recipes are meant.
- One id: the question is about one recipe (D4).
- 2 to 5 ids: a comparison.
- The aspect `other`: a fixed reply says that this cannot be compared and
  lists what can. No tool is called.

### D4. Values come from the recipe tools, not from the state
- For 2 to 5 recipes the orchestrator calls `compare_recipes` with the ids, in
  code. For one recipe it calls `get_recipe`.
- **Why:** the same rule as for the chosen recipe: a fact in a reply comes
  from a tool at the moment of the reply. The tool is also the one place where
  the comparison rules live (ties, unknown nutrition) and where they are
  tested.
- **Alternative rejected:** computing the comparison from the copies kept in
  the state. It would work today, because the state holds the same values,
  but it would be a second source of facts and a second copy of the rules.
  This answers the open question left in the agents change.

### D5. Code writes the comparison
A function turns the tool's result into the text of the reply. Numbers are
formatted by the same function the suggestions use, so a recipe shows the same
figure everywhere.

| Aspect | What the reply gives |
|---|---|
| `time` | Total time of each recipe, the fastest, and the difference |
| `prep_time` | The same as `time`, plus a line saying the catalog has total time only |
| `calories`, `carbs`, `fat` | The value per serving of each, the lowest, and the difference |
| `protein` | The value per serving of each, the highest, and the difference |
| `servings` | The value of each. No winner |
| `low_carb`, `vegetarian`, `dairy_free` | Yes or no for each recipe. No winner |
| `all` | Time, servings and nutrition of each, then the fastest and the ones with the fewest calories and carbohydrates |

- **Winner:** for time, carbohydrates and calories it is the one the tool
  names. For protein and fat, which the tool does not rank, code applies the
  same rules.
- **Difference:** computed in code from the tool's values. With three or more
  recipes it is the difference to the next one.
- **Tie:** when the best value is shared, the reply says the recipes are the
  same on that aspect and names no winner.
- **Unknown nutrition:** the recipe is listed as "nutrition not available" and
  left out of the winner. When no recipe has known nutrition the reply says
  so and names no winner.
- **One recipe:** its title and the value asked about, or all of them.

### D6. The model writes two sentences, without numbers
After the comparison text is built, one model call writes a short opening and
a closing sentence around it, as it does for suggestions. It receives the
comparison text and the stated preferences, so it can link the answer to what
the person wants ("since you are short on time").
- **Check in code:** a sentence that contains a digit is replaced by a fixed
  one. That makes "the model writes no number" true by construction.
- **Alternative rejected:** letting the model write the whole answer from the
  tool's result. It reads well, but it can state a wrong number or a wrong
  difference, and nothing would catch it.

### D7. Model calls in a comparison turn
- One call to understand the message and one for the two sentences: 2 calls.
- When the understand step needed its retry, the second call is skipped and
  fixed sentences are used, so the turn never goes over 2.
- The fixed replies in D3 need no second call.
- The search agent is never started.

### D8. A comparison changes nothing but the messages
The compare node adds the person's message and the reply to the history. It
does not write the preferences, the recipes shown, the latest suggestions or
the recipe chosen.
- The understand step returns preferences on every message. For the action
  `compare` they are ignored, so a comparison cannot change the next search.
- "The first one" after a comparison still means the first of the latest
  suggestions, because that list did not change.

### D9. When something fails
- The recipe tools cannot be reached, or the tool returns an error: a fixed
  reply says the comparison could not be made right now. The state is kept.
- The model call for the sentences fails: the fixed sentences are used and the
  comparison is still shown.

### D10. Limits and fixed text
- `COMPARE_MIN_RECIPES = 2`, `COMPARE_MAX_RECIPES = 5` (the tool's own limits)
  and `COMPARISON_MAX_MODEL_CALLS = 2` are named constants in settings.
- The fixed replies are constants next to the existing ones, so the language
  change finds all text written by code in one place.

### D11. Code layout
- `agents/records.py`: the action `compare` and the three new fields.
- `agents/comparison.py` (new): the checks in D3 and the text in D5. Pure
  functions with no model and no tool.
- `agents/orchestrator.py`: the `compare` node and its route.
- `agents/tools.py`: a `compare` method next to `get_recipe`.
- `agents/prompts.py`: the new action in the orchestrator's instructions, and
  the "no numbers" rule for the sentences.
- The terminal command does not change. It prints no "searching" line for a
  comparison.

### D12. Testing
- **Pure functions** in `comparison.py` are tested directly: every aspect,
  ties, unknown nutrition, one recipe, three recipes.
- **Orchestrator tests use the scripted model** and the real tools on the
  small index. Its rows already fit the scenarios: a 20-minute and a
  45-minute recipe, one with unknown nutrition, and two with equal values.
- **A check against the tool:** for time, carbohydrates and calories, the
  winner in the reply equals the one the tool names whenever there is no tie.
- **Live tests:** the comparison in the demo conversation, and the two
  scenarios that depend on the model's choice between comparing and
  searching. Expected cost: under one cent.

## Risks / Trade-offs

- **The model can pick the wrong recipes** (for example the second instead of
  the first) → the reply always names the recipes compared, so the person
  sees it; the evaluation suite will measure how often it happens.
- **The model can confuse refining and comparing** → two live tests cover the
  two example questions from the assignment; a wrong choice costs one turn,
  not a wrong fact.
- **A sentence without digits can still say something false** ("the second is
  lighter") → the prompt tells the model to leave the verdict to the text it
  is given; the evaluation suite will check that sentences agree with it.
- **A message that both states a preference and asks a comparison** loses the
  preference (D8) → accepted; the person can say it again.
- **Protein and fat are ranked in code, not by the tool** → a small copy of
  the tool's rule, covered by tests; moving it into `recipes-mcp` is a later
  option.
- **Fixed text is in English** → the language change will translate it, as
  for the other fixed replies.

## Open Questions

- Whether the second model call is worth its cost, or code should write the
  whole comparison reply. Decided with the evaluation suite.
- Whether `compare_recipes` should also rank protein and fat, so that D5 needs
  no rule of its own.