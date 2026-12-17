# recipe-agent Specification

## Purpose

Defines the recipe search agent: what it receives from the orchestrator, how it
works with the recipe tools, what it returns and when it stops.

## Requirements

### Requirement: Works from a brief
The search agent SHALL receive a brief, not the conversation. The brief SHALL
hold a description of what the person wants, and MAY hold a maximum total time,
maximum carbohydrates and calories per serving, diet restrictions (low-carb,
vegetarian, dairy-free), ingredients to avoid, recipe ids to leave out, and the
number of recipes wanted (between 1 and 5, 3 when not given).

#### Scenario: Brief with a description only
- **WHEN** the agent receives a brief that holds only "a quick weeknight dinner"
- **THEN** it searches without limits
- **AND** it returns at most 3 recipes

#### Scenario: No access to the conversation
- **WHEN** the agent runs
- **THEN** the only information it has about the person is what the brief holds

### Requirement: Reasons in a loop with the recipe tools
The search agent SHALL choose each step itself after reading the result of the
previous one: search, search again with different words or limits, get the
details of a recipe, compare recipes, or stop. It SHALL use only the tools of
the recipes MCP server.

#### Scenario: First search returns too little
- **WHEN** the first search returns fewer recipes than the brief asks for
- **THEN** the agent searches again with different words or a looser limit
- **AND** it does not return until it has enough recipes, has nothing left to try, or reaches the step limit

#### Scenario: First search is enough
- **WHEN** the first search returns recipes that meet the brief
- **THEN** the agent returns without searching again

### Requirement: Returns a structured result
The search agent SHALL return named fields, not free text: an outcome (found,
found with loosened limits, or nothing found), the recommended recipes in order
of preference, and the limits it loosened. Each recommended recipe SHALL hold
its id, title, total time, servings, nutrition per serving, diet flags and a
one-sentence reason it fits the brief.

#### Scenario: Reading the result
- **WHEN** the agent returns
- **THEN** the outcome, the recipes and the loosened limits can each be read as a field without parsing text
- **AND** every recommended recipe has a reason

### Requirement: Recommends only recipes the tools returned
Every recipe in the result SHALL be one a tool returned during the same run,
and its time, servings, nutrition and diet flags SHALL equal the values the tool
returned.

#### Scenario: Model names a recipe the tools did not return
- **WHEN** the model proposes a recipe id that no tool returned during the run
- **THEN** that recipe is not in the result

#### Scenario: Values match the catalog
- **WHEN** the agent returns a recipe
- **THEN** its total time and carbohydrates equal the values the tools returned for that id

### Requirement: Diet restrictions and exclusions are never loosened
The search agent SHALL NOT return a recipe that breaks a diet restriction in
the brief, contains an ingredient the brief says to avoid, or is in the list of
recipes to leave out.

#### Scenario: Ingredient to avoid
- **WHEN** the brief says to avoid mushrooms
- **THEN** no recommended recipe lists mushrooms among its ingredients

#### Scenario: Vegetarian with nothing else that fits
- **WHEN** the brief asks for vegetarian recipes and no vegetarian recipe meets the time limit
- **THEN** the agent loosens the time limit, not the vegetarian restriction

#### Scenario: Recipes already shown
- **WHEN** the brief lists recipe ids to leave out
- **THEN** none of them is in the result

### Requirement: Loosened limits are reported
The search agent MAY loosen a limit on time, carbohydrates or calories only
when no recipe meets the brief as given. It SHALL report each loosened limit
with the value asked for and the value used.

#### Scenario: Nothing within the time limit
- **WHEN** the brief asks for a maximum of 10 minutes and no recipe meets it with the other limits
- **THEN** the outcome is "found with loosened limits"
- **AND** the result says the time limit was 10 minutes and gives the value used

#### Scenario: Limits met
- **WHEN** enough recipes meet the brief as given
- **THEN** the list of loosened limits is empty

### Requirement: Reports plainly when nothing is found
The search agent SHALL return the outcome "nothing found" with an empty list of
recipes when no recipe fits, even after loosening limits. It SHALL NOT fill the
result with recipes that break the brief.

#### Scenario: Impossible brief
- **WHEN** no recipe in the catalog fits the brief after the agent has loosened the limits it may loosen
- **THEN** the outcome is "nothing found"
- **AND** the list of recipes is empty

### Requirement: Stops after a fixed number of steps
The search agent SHALL stop after at most 8 steps, where a step is one decision
by the model. When it reaches the limit it SHALL return the best result it has.

#### Scenario: Step limit reached
- **WHEN** the agent has taken 8 steps without deciding to stop
- **THEN** it returns the recipes found so far that meet the brief
- **AND** it makes no further model or tool calls

### Requirement: Survives tool errors
The search agent SHALL continue when a tool returns an error, using the error
message to correct its next call. When the tools cannot be reached at all, it
SHALL return a result that says the search failed, not raise an error.

#### Scenario: Tool rejects an input
- **WHEN** a tool returns an error because an input is out of range
- **THEN** the agent makes a corrected call or carries on with another step

#### Scenario: Recipe tools unavailable
- **WHEN** the recipes MCP server cannot be reached
- **THEN** the agent returns a result that says the search could not be done

### Requirement: Finds recipes for the demo request
With the real model and the real catalog, the search agent SHALL find recipes
for the request the assignment uses as its example.

#### Scenario: Low-carb Italian dinner in 30 minutes
- **WHEN** the brief asks for a low-carb Italian dinner with a maximum total time of 30 minutes
- **THEN** the agent returns 3 recipes
- **AND** each has a total time of 30 minutes or less and is flagged low-carb
- **AND** no limit was loosened

### Requirement: Unknown time never meets a time limit
When the brief sets a maximum total time, the search agent SHALL NOT return a
recipe whose total time is unknown as one that meets the brief, and SHALL NOT
loosen the time limit to fit such a recipe.

#### Scenario: The model proposes a recipe with unknown time
- **WHEN** the brief sets a maximum total time of 30 minutes
- **AND** the model proposes a 20-minute recipe and a recipe with unknown time
- **THEN** the result holds the 20-minute recipe only

#### Scenario: Only recipes with unknown time were proposed
- **WHEN** the brief sets a maximum total time of 30 minutes
- **AND** every recipe the model proposes has unknown time
- **THEN** the result says nothing was found
- **AND** no loosened limit is reported

#### Scenario: No time limit in the brief
- **WHEN** the brief sets no maximum total time
- **AND** the model proposes a recipe with unknown time
- **THEN** the result holds that recipe, with its time marked unknown
