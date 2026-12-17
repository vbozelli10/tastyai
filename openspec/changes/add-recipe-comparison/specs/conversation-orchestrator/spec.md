## ADDED Requirements

### Requirement: Answers comparison questions about shown recipes
When the person asks how recipes already shown compare, the orchestrator SHALL
answer from the recipe tools without running a search. The reply SHALL name
each recipe compared, give its value for the aspect asked about, and say which
one is lower and by how much.

#### Scenario: Total time of two recipes
- **WHEN** a 20-minute recipe and a 45-minute recipe have been shown and the person writes "how does the time of the first compare to the second?"
- **THEN** the reply names both recipes and gives 20 minutes and 45 minutes
- **AND** it says the first is 25 minutes faster
- **AND** no search is run

#### Scenario: Carbohydrates across all suggestions
- **WHEN** three recipes have been shown and the person writes "which of these has the fewest carbs?"
- **THEN** the reply gives the carbohydrates per serving of all three
- **AND** it names the one with the fewest

#### Scenario: Same value
- **WHEN** the two recipes compared have the same total time
- **THEN** the reply says they take the same time
- **AND** it names neither as faster

### Requirement: Compares what the catalog knows
The orchestrator SHALL compare recipes by total time, servings, calories,
protein, carbohydrates, fat, and the low-carb, vegetarian and dairy-free flags.
When the question names no aspect, the reply SHALL give total time, servings
and nutrition per serving for each recipe. When the question names an aspect
the catalog does not have, the reply SHALL say so and list what can be
compared.

#### Scenario: No aspect named
- **WHEN** the person writes "how do the first two compare?"
- **THEN** the reply gives total time, servings, calories, protein, carbohydrates and fat for both recipes

#### Scenario: Diet flag
- **WHEN** the person writes "which of these are vegetarian?"
- **THEN** the reply says, for each recipe in the latest suggestions, whether it is vegetarian

#### Scenario: Preparation time
- **WHEN** the person writes "how does the prep time of the first compare to the second?"
- **THEN** the reply compares the total time of the two recipes
- **AND** it says the catalog has total time only

#### Scenario: Aspect the catalog does not have
- **WHEN** the person writes "which one tastes better?"
- **THEN** the reply says it cannot compare taste and lists what it can compare
- **AND** it gives no opinion on which tastes better

### Requirement: Understands which recipes are meant
The orchestrator SHALL work out which shown recipes a question is about: by
position in the latest suggestions, by title, or as a group ("these", "all
three"), which means the latest suggestions. It SHALL compare only recipes
shown in this conversation, between 2 and 5 at a time.

#### Scenario: By position after a second list
- **WHEN** two lists of suggestions have been shown and the person writes "compare the first and the second"
- **THEN** the recipes compared are the first and second of the latest list

#### Scenario: By title
- **WHEN** a lasagna and a chicken parmesan have been shown and the person writes "is the lasagna lighter than the chicken parmesan?"
- **THEN** the recipes compared are those two
- **AND** the reply gives the calories of both

#### Scenario: A recipe from an earlier list
- **WHEN** the person names by title a recipe from the first list after a second list was shown
- **THEN** that recipe is compared

#### Scenario: Not clear which recipes
- **WHEN** four recipes have been shown and the person writes "which of the two is faster?"
- **THEN** the orchestrator asks which recipes they mean
- **AND** it does not call the recipe tools

#### Scenario: Nothing shown yet
- **WHEN** no recipe has been shown and the person writes "which one is quicker?"
- **THEN** the reply says there are no recipes to compare yet and offers to find some
- **AND** no search is run

### Requirement: Answers questions about one shown recipe
When the person asks for a value of one recipe already shown, the orchestrator
SHALL answer from the recipe tools without running a search.

#### Scenario: Calories of one recipe
- **WHEN** the person writes "how many calories does the second one have?"
- **THEN** the reply names the second recipe of the latest suggestions and gives its calories per serving
- **AND** no search is run

### Requirement: Comparison values come from the tools
Every value in a comparison reply SHALL equal the value the recipe tools
returned, and every difference SHALL be computed by code from those values. The
model SHALL NOT write a number in a comparison reply. Unknown nutrition SHALL be
reported as unknown.

#### Scenario: Values match the catalog
- **WHEN** a reply compares the carbohydrates of two recipes
- **THEN** each value equals the one in the catalog for that recipe
- **AND** the difference stated equals one value minus the other

#### Scenario: One recipe has unknown nutrition
- **WHEN** the person asks which of three recipes has the fewest calories and one of them has no known nutrition
- **THEN** the reply says nutrition is not available for that recipe
- **AND** it names the one with the fewest calories among the other two

#### Scenario: No recipe has known nutrition
- **WHEN** the person asks to compare the calories of two recipes and neither has known nutrition
- **THEN** the reply says nutrition is not available for either and names no winner

### Requirement: A comparison leaves the search as it was
A comparison SHALL NOT change the stated preferences, the recipes shown, the
latest suggestions or the recipe chosen.

#### Scenario: Refining after a comparison
- **WHEN** the person asked for a vegetarian dinner, then asks a comparison question, then writes "do you have something quicker?"
- **THEN** the next brief still holds the vegetarian restriction

#### Scenario: Choosing after a comparison
- **WHEN** the person compares the second and third suggestions and then writes "I'll take the first one"
- **THEN** the reply presents the first recipe of the latest suggestions

### Requirement: A comparison costs less than a search
For a comparison question the orchestrator SHALL make at most 2 model calls and
SHALL NOT start the search agent.

#### Scenario: Counting calls in a comparison turn
- **WHEN** the orchestrator answers a comparison question
- **THEN** it has made no more than 2 model calls
- **AND** it has not started the search agent

### Requirement: Survives a failed comparison
When the recipe tools fail during a comparison, the orchestrator SHALL say that
it could not compare the recipes right now and keep the conversation open.

#### Scenario: Recipe tools unavailable
- **WHEN** the compare tool cannot be reached
- **THEN** the reply says the comparison could not be made and invites the person to try again
- **AND** the conversation state is unchanged

## MODIFIED Requirements

### Requirement: Decides what each message needs
For each message the orchestrator SHALL choose one of four actions: answer
directly, ask one clarifying question, hand a search to the recipe search
agent, or compare recipes already shown.

#### Scenario: Greeting
- **WHEN** the person writes "hello"
- **THEN** the orchestrator answers without running a search

#### Scenario: Request too vague to search
- **WHEN** the person writes "I'm hungry" and has stated no preference
- **THEN** the orchestrator asks one question about what they would like
- **AND** it does not run a search

#### Scenario: Clear request
- **WHEN** the person writes "a vegetarian dinner in under 40 minutes"
- **THEN** the orchestrator hands a search to the recipe search agent

#### Scenario: Question about recipes already shown
- **WHEN** recipes have been shown and the person writes "which of these is the quickest?"
- **THEN** the orchestrator compares the recipes shown
- **AND** it does not run a search

#### Scenario: Asking for a different option
- **WHEN** recipes have been shown and the person writes "do you have an option with less carbs?"
- **THEN** the orchestrator hands a search to the recipe search agent
- **AND** it does not answer with a comparison

### Requirement: Handles the demo conversation
With the real models and the real catalog, the orchestrator SHALL carry the
conversation the assignment uses as its example, written in English, including
a comparison question.

#### Scenario: Request, refinement and choice
- **WHEN** the person asks for a low-carb Italian dinner, then asks for something quicker, then chooses one
- **THEN** the first reply suggests 2 or 3 low-carb recipes
- **AND** the second reply suggests a recipe with a shorter total time than the ones first shown
- **AND** the third reply presents the chosen recipe with its ingredients and directions

#### Scenario: Comparison in the conversation
- **WHEN** the person asks for a low-carb Italian dinner and then writes "how does the prep time of the first option compare to the second?"
- **THEN** the reply gives the total time of both recipes, equal to the values in the catalog
- **AND** it says which one is faster
- **AND** no search is run