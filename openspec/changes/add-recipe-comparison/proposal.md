# Proposal

## Why

The assistant can suggest recipes and refine a search ("something quicker",
"an option with less carbs"), but it cannot answer a question about the
recipes it has already shown. Someone who asks "how does the prep time of the
first option compare to the second?" does not want a new search. They want a
direct answer about two recipes that are already on the screen.

The assignment asks for this as part of the conversation, not as a separate
feature. The recipes MCP server already has a `compare_recipes` tool that
returns the time, servings, nutrition and diet flags of several recipes and
says which is fastest and which has the fewest carbohydrates and calories.
Nothing in the conversation uses it yet.

## What Changes

- Add a comparison action to the orchestrator:
  - On each message it now also decides whether the person is asking about
    recipes already shown, and if so which recipes and which aspect.
  - It understands references to shown recipes by position ("the first and
    the second"), by title ("the lasagna") and as a group ("these", "all
    three").
  - It calls the `compare_recipes` tool directly, in code. No search runs.
- Answer comparison questions about what the catalog knows: total time,
  servings, calories, protein, carbohydrates, fat and the diet flags.
  - The reply names the recipes compared, gives the value for each, and says
    which is lower and by how much.
  - A question with no aspect ("which one is better for me?") gets all the
    values side by side.
- Answer a question about one shown recipe the same way ("how many calories
  does the second one have?").
- Keep the rule that the model writes sentences and code writes facts: the
  model decides which recipes and which aspect the question is about, and
  code writes every number from the tool's result.
- Say so plainly when the comparison cannot be made as asked:
  - A recipe with unknown nutrition is reported as unknown, not guessed.
  - The catalog has total time only, so a question about preparation time is
    answered with total time and says so.
  - For an aspect the catalog does not have (taste, difficulty, price), the
    reply says so and lists what can be compared.
  - When it is not clear which recipes are meant, the orchestrator asks.
- Keep refining and comparing apart: "do you have one with fewer carbs?" is
  still a new search, "which of these has fewer carbs?" is a comparison.
- Extend the demo conversation with a comparison question between the
  suggestions and the choice.

Out of scope for this change: comparing recipes that were not shown in the
conversation, comparing by ingredients or directions, detecting the language
of the person, generating an image, memory across sessions, tracing and the
evaluation suite.

## Capabilities

### New Capabilities
None.

### Modified Capabilities
- `conversation-orchestrator`: gains requirements for comparison questions,
  and "Decides what each message needs" gains a fourth action, compare.
  `recipes-mcp` is used as it is; its requirements do not change.

## Impact

- Changed code: the orchestrator (a new action and a new step in the turn),
  its records, its prompt and the code that writes replies.
- New dependencies: none.
- Cost: a comparison turn runs no search and makes at most 2 model calls, so
  it costs less than a search turn. The limit of 3 model calls per turn does
  not change.
- Tests: scripted tests for each kind of comparison question, and one live
  test that asks a comparison question in the demo conversation.
- Later changes: language detection must also cover the comparison replies,
  and the evaluation suite will check that comparison answers match the
  catalog.