# conversation-orchestrator Specification

## Purpose

Defines the orchestrator: the agent that owns the conversation state, decides
what each message needs, hands searches to the recipe search agent and writes
every reply the person sees.

## Requirements

### Requirement: Owns the conversation state
The orchestrator SHALL keep, for one session, the messages exchanged, the
preferences the person has stated, the recipes shown so far and the recipe
chosen. No other component SHALL keep conversation state.

#### Scenario: Preference stated earlier still applies
- **WHEN** the person says they are vegetarian and, two messages later, asks for a quick lunch
- **THEN** the search that follows is restricted to vegetarian recipes

#### Scenario: New session
- **WHEN** a new session starts
- **THEN** it has no messages, preferences, shown recipes or chosen recipe

### Requirement: Understands stated preferences
The orchestrator SHALL read from the person's words a maximum total time, limits
on carbohydrates and calories, diet restrictions (low-carb, vegetarian,
dairy-free) and ingredients to avoid, and keep them as named values in the
conversation state.

#### Scenario: Several preferences in one message
- **WHEN** the person writes "something Italian and low-carb for tonight, I have 30 minutes"
- **THEN** the state holds the low-carb restriction and a maximum total time of 30 minutes
- **AND** the description of what they want mentions an Italian dinner

#### Scenario: Ingredient to avoid
- **WHEN** the person writes "no mushrooms, please"
- **THEN** the state lists mushrooms as an ingredient to avoid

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

### Requirement: Delegates with a brief
When it hands over a search, the orchestrator SHALL give the search agent a
brief that holds a description of what the person wants, every preference in
the state and the ids of the recipes already shown. It SHALL NOT pass the
conversation.

#### Scenario: Brief carries the state
- **WHEN** the state holds the low-carb restriction, a maximum of 30 minutes and two recipes already shown
- **THEN** the brief holds the low-carb restriction, the 30-minute limit and those two recipe ids

### Requirement: Suggests two or three recipes
After a search that found recipes, the orchestrator SHALL suggest up to 3 of
them, each with its title, total time and a short reason it fits. It SHALL add
the suggested recipes to the recipes shown.

#### Scenario: Three recipes found
- **WHEN** the search agent returns 3 recipes
- **THEN** the reply names the 3 recipes with the total time of each
- **AND** the state lists the 3 recipes as shown

### Requirement: Follow-ups refine the search
When the person adds or changes a condition, the orchestrator SHALL update the
preferences and search again with all of them. Earlier preferences SHALL stay
in force until the person changes them.

#### Scenario: Something quicker
- **WHEN** the person has been shown a recipe that takes 45 minutes and writes "I like it, but do you have something quicker?"
- **THEN** the next brief has a maximum total time below 45 minutes
- **AND** it still holds every earlier preference

#### Scenario: Fewer carbohydrates
- **WHEN** the person writes "do you have an option with less carbs?" after seeing suggestions
- **THEN** the next brief has a carbohydrate limit below the lowest value among the recipes shown

#### Scenario: Preference changed
- **WHEN** the person said 30 minutes earlier and now writes "actually, I have an hour"
- **THEN** the maximum total time in the state becomes 60 minutes

### Requirement: Presents the chosen recipe in full
When the person chooses one of the recipes shown, the orchestrator SHALL record
it as the recipe chosen and present it in full: title, total time, servings,
nutrition per serving, ingredients and step-by-step directions.

#### Scenario: Choosing by position
- **WHEN** the person writes "I'll take the second one"
- **THEN** the reply presents the second recipe shown, with its ingredients and directions
- **AND** the state records it as the recipe chosen

#### Scenario: Nutrition unknown
- **WHEN** the chosen recipe has no known nutrition
- **THEN** the reply says nutrition is not available for it and gives no nutrition values

### Requirement: Recipe facts come from the tools
Every recipe title, time, serving count, nutrition value, ingredient and
direction in a reply SHALL equal the value the recipe tools returned. The
orchestrator SHALL NOT suggest a recipe the search agent did not return.

#### Scenario: Values in a suggestion
- **WHEN** a reply suggests a recipe
- **THEN** the total time shown equals the value in the catalog for that recipe

#### Scenario: Full recipe
- **WHEN** a reply presents the chosen recipe
- **THEN** its ingredients and directions are the ones in the catalog, in the same order

### Requirement: Says plainly when limits were loosened or nothing fits
When the search agent loosened a limit, the reply SHALL say which limit and
what value was used. When nothing was found, the reply SHALL say so and suggest
a condition the person could relax.

#### Scenario: Time limit loosened
- **WHEN** the search agent reports that it loosened the time limit from 10 to 20 minutes
- **THEN** the reply says nothing was found within 10 minutes and that the suggestions take up to 20

#### Scenario: Nothing found
- **WHEN** the search agent returns "nothing found"
- **THEN** the reply says no recipe fits
- **AND** it suggests no recipe

### Requirement: Stays on the subject of food
The orchestrator SHALL decline requests that are not about food, cooking or
meals, politely and without running a search, and offer to help find a meal.

#### Scenario: Unrelated request
- **WHEN** the person writes "write me a cover letter"
- **THEN** the reply declines and offers help with meals
- **AND** no search is run

### Requirement: Survives a failed search
When the search agent reports that the search could not be done, the
orchestrator SHALL tell the person, keep the conversation state and stay ready
for the next message.

#### Scenario: Recipe tools unavailable
- **WHEN** the search agent returns a result that says the search failed
- **THEN** the reply says recipes cannot be searched right now
- **AND** the preferences stated so far are still in the state

### Requirement: A turn has a known maximum cost
For one message from the person, the orchestrator SHALL make at most 3 model
calls of its own and start at most one run of the search agent.

#### Scenario: Counting calls in a turn
- **WHEN** the orchestrator handles one message
- **THEN** it has made no more than 3 model calls
- **AND** it has started the search agent no more than once

### Requirement: Models are set in configuration
The model for each agent SHALL be set in configuration, and the OpenRouter API
key SHALL be read from the environment. A missing key SHALL give a message that
names the variable to set.

#### Scenario: API key missing
- **WHEN** a conversation is started without the API key in the environment
- **THEN** it stops with a message that names the variable to set
- **AND** no model call is made

### Requirement: Conversation in the terminal
A command SHALL start a conversation in the terminal. It SHALL start the
recipes MCP server itself and stop it when the conversation ends.

#### Scenario: Starting and ending
- **WHEN** the person runs the command, exchanges messages and types "exit"
- **THEN** the command ends
- **AND** the recipes MCP server it started is no longer running

#### Scenario: Search index missing
- **WHEN** the command is run before the search index has been built
- **THEN** it stops with a message that names `tastyai-data run all`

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

### Requirement: Says when a recipe's time is not known
The orchestrator SHALL state "time not stated" for a recipe whose total time
is unknown, wherever a reply would give its time, and SHALL NOT give a number
of minutes for it.

#### Scenario: A suggestion with unknown time
- **WHEN** a suggested recipe has unknown time
- **THEN** its line in the reply says "time not stated"
- **AND** the reply holds no number of minutes for that recipe

#### Scenario: The full recipe
- **WHEN** the person chooses a recipe with unknown time
- **THEN** the full recipe says the total time is not stated in the recipe

#### Scenario: Comparing time when one is unknown
- **WHEN** the person asks which of three shown recipes is the quickest
- **AND** one of them has unknown time
- **THEN** the reply gives the time of the other two and names the faster of them
- **AND** it says the time of the third is not stated

#### Scenario: Comparing time when none is known
- **WHEN** the person asks which of two shown recipes is quicker
- **AND** both have unknown time
- **THEN** the reply says the time of both is not stated
- **AND** it names neither as faster

#### Scenario: Asking for the time of one recipe
- **WHEN** the person asks how long a shown recipe with unknown time takes
- **THEN** the reply says its time is not stated in the recipe

### Requirement: Quicker options have a known time
When the person asks for something quicker, every recipe the orchestrator
suggests in reply SHALL have a known total time within the time limit of the
search, unless the reply says the limit was loosened.

#### Scenario: Something quicker
- **WHEN** the person asks for something quicker after a list of suggestions
- **THEN** every recipe in the new list has a known total time
- **AND** each is at or under the time limit of the search

#### Scenario: Something quicker after suggestions with unknown time
- **WHEN** none of the latest suggestions has a known time
- **AND** the person asks for something quicker
- **THEN** a search runs with a time limit
- **AND** every recipe in the new list has a known total time

#### Scenario: Something quicker with the real models
- **WHEN** the demo conversation is run with the real models and the full catalog
- **AND** the person says "I don't have much time. Do you have something quicker?"
- **THEN** every recipe suggested in reply has a known total time
